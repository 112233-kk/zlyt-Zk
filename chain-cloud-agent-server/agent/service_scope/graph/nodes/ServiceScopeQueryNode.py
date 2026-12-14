"""节点2：服务范围查询

职责（纯代码，不调用大模型）：
    1. 用地址坐标查询直接覆盖该点的服务范围（GET /scopes/location）；
    2. 查询相邻网点服务范围（GET /scopes/adjacent）；
    3. 调用 transport 服务补全机构名称、经纬度、状态；
    4. 过滤停用机构和重复机构，计算与客户地址的直线距离。

设计要点：
    1. 工具函数是同步 requests 调用，必须用 asyncio.to_thread 包装，避免阻塞事件循环；
    2. 机构补全是典型 N+1 查询，这里用信号量控制并发（默认 5），显著降低耗时；
    3. 任何一个服务不可用都只记录 errors，返回空列表，由路由决定是否走无候选兜底。
"""
import asyncio
import math
from typing import Dict, Iterable, List, Optional, Set

from config import logger
from tools import query_adjacent_service_scope_list, query_organ_info, query_service_scope_list
from tools.result import OrganInfo, ServiceScopeDTO

from ..GraphState import GraphState, ScopeWorkflowStopped
from ..domain.enums import ServiceMatchType, StationType
from ..domain.models import AddressInfo, StationInfo

# 相邻网点默认返回数量
MAX_ADJACENT_DEFAULT = 10
# 机构信息补全的并发度
ORGAN_LOOKUP_CONCURRENCY = 5
# 当前没有负载/服务质量数据源，先用默认值（中等负载、普通服务）
DEFAULT_LOAD_STATUS = 50
DEFAULT_SERVICE_QUALITY = "普通"


class ServiceScopeQueryNode:
    """服务范围查询节点：坐标 -> 直接覆盖站点 + 相邻站点"""

    def __init__(self, max_adjacent: int = MAX_ADJACENT_DEFAULT, stop_checker=None):
        """
        Args:
            max_adjacent: 相邻网点查询数量上限
            stop_checker: 停止检查函数，签名 (session_id) -> bool
        """
        self.max_adjacent = max_adjacent
        self.stop_checker = stop_checker

    def _check_stop(self, state: GraphState):
        if self.stop_checker and self.stop_checker(state.get("session_id", "")):
            raise ScopeWorkflowStopped("任务已被用户停止")

    async def process(self, state: GraphState) -> dict:
        """执行服务范围查询"""
        self._check_stop(state)
        errors = list(state.get("errors") or [])
        address_info: Optional[AddressInfo] = state.get("address_info")

        # 1. 坐标校验：没有坐标就无法查范围
        if address_info is None or not address_info.has_coordinate():
            errors.append("缺少有效坐标，无法查询服务范围")
            return {"service_scopes": [], "adjacent_scopes": [], "errors": errors}

        station_type = StationType(int(state.get("station_type") or StationType.ORGANIZATION))
        longitude = float(address_info.longitude)
        latitude = float(address_info.latitude)

        # 2. 并行查询直接覆盖范围与相邻网点（to_thread 避免阻塞事件循环）
        direct_result, adjacent_result = await asyncio.gather(
            asyncio.to_thread(query_service_scope_list, int(station_type), longitude, latitude),
            asyncio.to_thread(
                query_adjacent_service_scope_list, int(station_type), longitude, latitude, self.max_adjacent
            )
        )

        if direct_result is None:
            errors.append("服务范围查询失败：service-scope 服务不可用或返回异常")
            direct_result = []
        if adjacent_result is None:
            errors.append("相邻网点查询失败：service-scope 服务不可用或返回异常")
            adjacent_result = []

        # 3. 排除直接覆盖的网点，避免同一网点既算"直接"又算"相邻"
        direct_bids = {self._to_bid(item) for item in direct_result}
        direct_bids.discard(None)
        adjacent_result = [item for item in adjacent_result if self._to_bid(item) not in direct_bids]

        # 4. 并发补全机构信息（名称、经纬度、状态）
        all_bids = {self._to_bid(item) for item in list(direct_result) + list(adjacent_result)}
        all_bids.discard(None)
        organ_map = await self._load_organs(all_bids)

        # 5. 组装 StationInfo
        service_scopes = self._build_stations(direct_result, address_info, organ_map, station_type,
                                             ServiceMatchType.DIRECT)
        adjacent_scopes = self._build_stations(adjacent_result, address_info, organ_map, station_type,
                                               ServiceMatchType.ADJACENT)

        if not service_scopes:
            errors.append("未查询到直接覆盖该地址的服务范围")

        logger.info(f"【ServiceScopeQueryNode】查询完成: 直接覆盖 {len(service_scopes)} 个, "
                    f"相邻网点 {len(adjacent_scopes)} 个")
        return {
            "service_scopes": service_scopes,
            "adjacent_scopes": adjacent_scopes,
            "errors": errors
        }

    @staticmethod
    def _to_bid(scope: ServiceScopeDTO) -> Optional[int]:
        """把服务范围记录中的 bid 转成 int，非法值返回 None"""
        if scope is None or scope.bid is None:
            return None
        try:
            return int(scope.bid)
        except (TypeError, ValueError):
            return None

    async def _load_organs(self, bids: Iterable[int]) -> Dict[int, OrganInfo]:
        """并发查询机构信息，用信号量限制并发度，失败返回空字典项"""
        bid_list = list(bids)
        if not bid_list:
            return {}

        semaphore = asyncio.Semaphore(ORGAN_LOOKUP_CONCURRENCY)

        async def load(bid: int):
            async with semaphore:
                organ = await asyncio.to_thread(query_organ_info, str(bid))
                return bid, organ

        results = await asyncio.gather(*(load(bid) for bid in bid_list), return_exceptions=True)
        organ_map: Dict[int, OrganInfo] = {}
        for item in results:
            # 单个机构查询异常不影响整体流程
            if isinstance(item, Exception) or not isinstance(item, tuple):
                logger.warning(f"【ServiceScopeQueryNode】机构信息查询异常: {item}")
                continue
            bid, organ = item
            if organ is not None:
                organ_map[bid] = organ
        return organ_map

    @staticmethod
    def _build_stations(scopes: List[ServiceScopeDTO], address_info: AddressInfo,
                        organ_map: Dict[int, OrganInfo], station_type: StationType,
                        match_type: ServiceMatchType) -> List[StationInfo]:
        """把服务范围记录 + 机构信息组装为 StationInfo 列表"""
        stations: List[StationInfo] = []
        for scope in scopes:
            bid = ServiceScopeQueryNode._to_bid(scope)
            if bid is None:
                continue

            organ = organ_map.get(bid)
            # 停用机构不参与推荐
            if organ is not None and organ.status is False:
                logger.info(f"【ServiceScopeQueryNode】跳过停用机构: bid={bid}")
                continue

            name = organ.name if organ and organ.name else f"网点{bid}"
            longitude = float(organ.longitude) if organ and organ.longitude is not None else 0.0
            latitude = float(organ.latitude) if organ and organ.latitude is not None else 0.0
            distance = None
            if organ and organ.longitude is not None and organ.latitude is not None:
                distance = ServiceScopeQueryNode._distance_km(
                    float(address_info.longitude), float(address_info.latitude), longitude, latitude
                )

            stations.append(StationInfo(
                bid=bid,
                type=station_type,
                name=name,
                address=organ.address if organ and organ.address else "",
                longitude=longitude,
                latitude=latitude,
                load_status=DEFAULT_LOAD_STATUS,
                service_quality=DEFAULT_SERVICE_QUALITY,
                match_type=match_type,
                distance=distance
            ))
        return stations

    @staticmethod
    def _distance_km(lng1: float, lat1: float, lng2: float, lat2: float) -> float:
        """用 Haversine 公式计算两点间直线距离（公里）"""
        radius = 6371.0
        phi1, phi2 = math.radians(lat1), math.radians(lat2)
        delta_phi = math.radians(lat2 - lat1)
        delta_lambda = math.radians(lng2 - lng1)
        a = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
        return round(2 * radius * math.asin(math.sqrt(a)), 2)
