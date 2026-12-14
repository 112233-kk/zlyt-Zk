"""图条件路由：决定节点执行完后走哪条分支"""
from .GraphState import GraphState


def route_after_address_analysis(state: GraphState) -> str:
    """地址分析后：有有效坐标→查询服务范围，否则→错误处理"""
    address_info = state.get("address_info")
    if address_info is not None and address_info.has_coordinate():
        return "service_scope_query"
    return "error_handler"


def route_after_scoring(state: GraphState) -> str:
    """评分后：有候选→推荐，否则→无候选兜底"""
    if state.get("candidates"):
        return "station_recommender"
    return "no_candidates"


def route_after_recommendation(state: GraphState) -> str:
    """推荐后：始终进入报告生成，统一润色输出"""
    return "report_generation"
