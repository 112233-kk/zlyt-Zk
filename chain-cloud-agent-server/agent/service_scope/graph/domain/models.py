"""服务范围推荐工作流的领域模型

说明：
    1. 带 Field(description=...) 的模型主要用于约束大模型的结构化输出；
    2. GraphDecision 及 *Out 模型是最终对外输出结构，字段名与文档/Java 端保持一致（snake_case）；
    3. 所有列表字段使用 default_factory，避免可变默认值被多个实例共享。
"""
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from .enums import ServiceMatchType, StationType


class AddressInfo(BaseModel):
    """地址解析结果：自然语言地址 -> 省市区 + 经纬度"""
    # 原始地址
    raw_address: str = Field(default="", description="用户输入的原始地址")
    # 省
    parsed_province: Optional[str] = Field(default=None, description="解析出的省份名称")
    # 市
    parsed_city: Optional[str] = Field(default=None, description="解析出的城市名称")
    # 区县
    parsed_district: Optional[str] = Field(default=None, description="解析出的区县名称")
    # 街道/道路
    parsed_street: Optional[str] = Field(default=None, description="解析出的街道或道路名称")
    # 经度
    longitude: Optional[float] = Field(default=None, description="经度，WGS84/GCJ02，必须是数字")
    # 纬度
    latitude: Optional[float] = Field(default=None, description="纬度，WGS84/GCJ02，必须是数字")
    # 地理编码置信度：high/medium/low
    geo_confidence: Optional[str] = Field(
        default=None, description="地理编码置信度，只能取 high、medium、low 之一"
    )
    # 坐标精度说明
    coordinate_precision: Optional[str] = Field(
        default=None, description="坐标精度说明，例如 门牌级、道路级、城市级"
    )

    def has_coordinate(self) -> bool:
        """经纬度是否齐全且取值合法"""
        if self.longitude is None or self.latitude is None:
            return False
        return -180.0 <= float(self.longitude) <= 180.0 and -90.0 <= float(self.latitude) <= 90.0


class StationInfo(BaseModel):
    """单个站点的完整信息（服务范围 + 机构信息补全的结果）"""
    # 业务ID（机构ID或快递员ID）
    bid: int
    # 站点类型
    type: StationType = StationType.ORGANIZATION
    # 站点名称
    name: str = ""
    # 站点地址
    address: str = ""
    # 经度
    longitude: float = 0.0
    # 纬度
    latitude: float = 0.0
    # 负载状态（0-100，数值越大越忙）；当前无数据源，默认按中等负载 50
    load_status: int = Field(default=50, description="负载状态，0-100，数值越大越忙")
    # 服务质量：优质/普通/基础；当前无数据源，默认普通
    service_quality: str = Field(default="普通", description="服务质量，取值为 优质、普通、基础")
    # 服务范围匹配类型
    match_type: ServiceMatchType = ServiceMatchType.DIRECT
    # 与客户地址的距离（公里），未知时为 None
    distance: Optional[float] = Field(default=None, description="与客户地址的直线距离，单位公里")


class StationScore(BaseModel):
    """站点各维度评分结果"""
    # 业务ID
    bid: int
    # 总分（0-100）
    total_score: float = 0.0
    # 各维度得分，键为维度名（SERVICE_MATCH/DISTANCE/LOAD_STATUS/SERVICE_QUALITY）
    dimension_scores: Dict[str, float] = Field(default_factory=dict)
    # 各维度评分依据（中文短句）
    reasons: List[str] = Field(default_factory=list)


class CandidateStation(BaseModel):
    """候选站点及其评分"""
    station: StationInfo
    score: StationScore


class RecommendationDraft(BaseModel):
    """推荐节点的大模型输出结构（内部模型，最终会再加工为 GraphDecision）"""
    # 推荐站点业务ID，必须来自候选列表
    recommended_bid: Optional[int] = Field(default=None, description="推荐站点的 bid，必须来自候选列表")
    # 决策置信度（0-1）
    decision_confidence: float = Field(default=0.0, description="决策置信度，0 到 1 之间的小数")
    # 是否需要人工复核
    manual_review: bool = Field(default=True, description="是否需要人工复核")
    # 原因码列表
    reason_codes: List[str] = Field(default_factory=list, description="原因码列表")
    # 推荐说明
    recommendation_text: str = Field(default="", description="推荐结论的自然语言说明")
    # 风险说明
    risk_summary: str = Field(default="", description="地址/推荐过程的风险说明")
    # 推荐理由列表
    reasons: List[str] = Field(default_factory=list, description="推荐理由列表，每条一句话")


class ReportDraft(BaseModel):
    """报告生成节点的大模型输出结构"""
    # 推荐说明
    recommendation_text: str = Field(default="", description="给最终用户看的中文推荐说明")
    # 风险说明
    risk_summary: str = Field(default="", description="给最终用户看的中文风险说明")
    # 推荐理由列表
    reasons: List[str] = Field(default_factory=list, description="推荐理由列表，每条一句话")


class RecommendedStationOut(BaseModel):
    """最终输出：推荐站点（只保留ID和名称）"""
    station_id: Optional[str] = None
    station_name: Optional[str] = None


class CandidateStationOut(BaseModel):
    """最终输出：候选站点（ID、名称、评分）"""
    station_id: Optional[str] = None
    station_name: Optional[str] = None
    score: float = 0.0


class GraphDecision(BaseModel):
    """LangGraph 最终决策输出，字段与文档示例/Java 端 ServiceScopeResponse 对齐"""
    # 推荐站点
    recommended_station: Optional[RecommendedStationOut] = None
    # 候选站点列表（按评分降序）
    candidate_stations: List[CandidateStationOut] = Field(default_factory=list)
    # 决策置信度（0-1）
    decision_confidence: float = 0.0
    # 是否需要人工复核
    manual_review: bool = True
    # 原因码列表
    reason_codes: List[str] = Field(default_factory=list)
    # 推荐说明
    recommendation_text: str = ""
    # 风险说明
    risk_summary: str = ""
    # 推荐理由列表
    reasons: List[str] = Field(default_factory=list)
    # 执行过程中的错误信息（空列表表示无错误）
    errors: List[str] = Field(default_factory=list)
