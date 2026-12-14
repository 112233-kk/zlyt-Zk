"""服务范围查询工具 - 提供基于位置的查询服务范围的 LangChain 工具

对应 Java 服务：chain-cloud-ms-service-scope（原始配置见 application.yml 的 cc.services.service-scope）
对外接口：
    GET /scopes/location  —— 查询某个坐标点落在哪些服务范围内
    GET /scopes/adjacent  —— 查询某个坐标点所在服务范围的相邻网点

说明：
    1. 内部函数（query_service_scope_list / query_adjacent_service_scope_list）直接返回
       ServiceScopeDTO 列表，供 LangGraph 节点做确定性处理；
    2. @tool 装饰的包装函数返回 JSON 字符串，供大模型使用；
    3. 向下兼容 Java 端「直接返回数组」和「{code,data} 包装」两种响应格式。
"""
from typing import List, Optional

from langchain.tools import tool

from config import config_manager, logger
from tools.result import ServiceScopeDTO, build_dataclass
from util import HttpClientUtil, JsonUtil
from util.NacosServiceSelector import NacosServiceSelector

# 服务范围类型：1-机构，2-快递员（与 Java 端 ServiceTypeEnum 保持一致）
SERVICE_TYPE_ORGAN = 1
SERVICE_TYPE_COURIER = 2


def _query_service_scope_data(url: str, tool_name: str, params: dict) -> Optional[List[ServiceScopeDTO]]:
    """
    通用的服务范围查询数据请求方法

    Args:
        url: 请求 URL（例如 /scopes/location）
        tool_name: 工具名称（用于日志）
        params: 请求参数

    Returns:
        ServiceScopeDTO 列表；服务不可用或返回异常时返回 None
    """
    try:
        # 使用 NacosServiceSelector 选择服务实例并构建完整 URL
        server_name = config_manager.get("cc.services.service-scope")
        full_url = NacosServiceSelector.get_url(server_name, url)
        if not full_url:
            logger.error(f"【Tool】 {tool_name} 服务 {server_name} 无可用实例")
            return None

        # 发起 HTTP GET 请求查询服务范围（内部服务不校验用户身份，token 传空串）
        response_data = HttpClientUtil.get(full_url, "", params)
        logger.debug(f"【Tool】 {tool_name} url={full_url}, params={params}, response_data={response_data}")

        if not response_data:
            logger.error(f"Failed to query service scope from {full_url}")
            return None

        # 兼容两种返回结构：直接返回数组，或 {code, data} 包装
        rows = response_data
        if isinstance(response_data, dict):
            rows = response_data.get("data")

        if not isinstance(rows, list):
            logger.error(f"【Tool】 {tool_name} 返回格式异常: {type(response_data).__name__}")
            return None

        # 转换为 ServiceScopeDTO 对象列表（build_dataclass 会过滤 Java 端多返回的字段）
        service_scope_list = []
        for item in rows:
            if isinstance(item, dict):
                service_scope_list.append(build_dataclass(ServiceScopeDTO, item))
        return service_scope_list
    except Exception as e:
        logger.error(f"【Tool】 {tool_name} 查询服务范围失败: {e}")
        return None


def query_service_scope_list(type: int, longitude: float, latitude: float) -> Optional[List[ServiceScopeDTO]]:
    """
    根据位置信息查询服务范围（直接覆盖该坐标的网点）

    Args:
        type: 类型，1-机构，2-快递员 (必填)
        longitude: 经度 (必填)
        latitude: 纬度 (必填)

    Returns:
        ServiceScopeDTO 列表，失败时返回 None
    """
    # 构建请求参数：坐标顺序为 [经度, 纬度]，与 Java 端保持一致
    params = {
        "type": type,
        "longitude": longitude,
        "latitude": latitude
    }
    return _query_service_scope_data("/scopes/location", "query_service_scope_list", params)


def query_adjacent_service_scope_list(type: int, longitude: float, latitude: float,
                                      limit: int = 10) -> Optional[List[ServiceScopeDTO]]:
    """
    根据位置信息查询相邻网点服务范围

    Args:
        type: 类型，1-机构，2-快递员 (必填)
        longitude: 经度 (必填)
        latitude: 纬度 (必填)
        limit: 返回数量限制，默认 10

    Returns:
        ServiceScopeDTO 列表，失败时返回 None
    """
    params = {
        "type": type,
        "longitude": longitude,
        "latitude": latitude,
        "limit": limit
    }
    return _query_service_scope_data("/scopes/adjacent", "query_adjacent_service_scope_list", params)


@tool
def query_service_scope_tool(type: int, longitude: float, latitude: float) -> str:
    """
    根据位置信息查询服务范围（哪些网点覆盖该坐标）

    Args:
        type: 类型，1-机构，2-快递员 (必填)
        longitude: 经度 (必填)
        latitude: 纬度 (必填)

    Returns:
        JSON 字符串，包含服务范围查询结果列表。每个结果包含以下字段：
        - bid: 业务id，可以是机构或快递员
        - type: 类型，1-机构，2-快递员
        - polygon: 多边形坐标点列表，至少3个坐标点，首尾坐标必须相同
        - created: 创建时间
        - updated: 更新时间
    """
    result = query_service_scope_list(type, longitude, latitude)
    if result is None:
        return JsonUtil.to_str({"error": "服务范围查询失败，服务不可用或返回异常"})
    return JsonUtil.to_str(result)


@tool
def query_adjacent_service_scope_tool(type: int, longitude: float, latitude: float, limit: int = 10) -> str:
    """
    根据位置信息查询相邻网点服务范围

    Args:
        type: 类型，1-机构，2-快递员 (必填)
        longitude: 经度 (必填)
        latitude: 纬度 (必填)
        limit: 返回数量限制，默认 10

    Returns:
        JSON 字符串，包含相邻网点服务范围列表（字段同 query_service_scope_tool）
    """
    result = query_adjacent_service_scope_list(type, longitude, latitude, limit)
    if result is None:
        return JsonUtil.to_str({"error": "相邻网点查询失败，服务不可用或返回异常"})
    return JsonUtil.to_str(result)
