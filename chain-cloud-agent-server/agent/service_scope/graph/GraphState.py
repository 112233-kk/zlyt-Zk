"""LangGraph 工作流状态定义

GraphState 是整张图共享的"数据背包"：
    每个节点读取需要的字段，返回需要更新的字段，LangGraph 负责合并。
"""
from typing import Optional, TypedDict

from .domain.enums import StationType
from .domain.models import AddressInfo, CandidateStation, GraphDecision, StationInfo


class ScopeWorkflowStopped(Exception):
    """工作流被用户主动停止时抛出的内部异常，由 ServiceScopeAgent 捕获"""


class GraphState(TypedDict, total=False):
    """推荐工作流状态（字段均可选，节点按需读写）"""
    # 用户输入的原始地址
    raw_address: str
    # 会话ID（用于停止标记检查）
    session_id: str
    # 查询的站点类型：1-机构，2-快递员
    station_type: StationType
    # 地址解析结果（含经纬度）
    address_info: Optional[AddressInfo]
    # 直接覆盖该坐标的站点
    service_scopes: list[StationInfo]
    # 相邻网点
    adjacent_scopes: list[StationInfo]
    # 评分后的候选站点
    candidates: list[CandidateStation]
    # 已评分的候选站点（与 candidates 一致，便于报告节点读取）
    scored_candidates: list[CandidateStation]
    # 最终决策
    decision: Optional[GraphDecision]
    # 执行过程中的错误信息
    errors: list[str]
