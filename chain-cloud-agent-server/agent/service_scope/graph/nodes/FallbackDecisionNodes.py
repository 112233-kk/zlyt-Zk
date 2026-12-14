"""兜底决策节点：地址异常 / 无候选网点

这两个节点不是"智能"节点，只负责在图走不通时产出结构完整的空决策，
保证调用方（Java 端）拿到的 JSON 字段永远齐全。
"""
from ..GraphState import GraphState
from ..domain.ReasonCodes import ReasonCode
from ..domain.models import GraphDecision


def error_handler_node(state: GraphState) -> dict:
    """地址分析失败或没有有效坐标时的兜底决策"""
    errors = list(state.get("errors") or [])
    if not errors:
        errors.append("地址分析失败或坐标缺失")

    address_info = state.get("address_info")
    raw_address = address_info.raw_address if address_info is not None else state.get("raw_address", "")

    decision = GraphDecision(
        recommended_station=None,
        candidate_stations=[],
        decision_confidence=0.0,
        manual_review=True,
        reason_codes=[ReasonCode.ADDRESS_UNCERTAIN.value],
        recommendation_text="未能解析出有效地址坐标，无法完成网点推荐，请补充省市区和道路门牌号后重试。",
        risk_summary=f"地址识别失败或坐标缺失，原始地址：{raw_address or '空'}。",
        reasons=[],
        errors=list(dict.fromkeys(errors))
    )
    return {"decision": decision, "errors": errors}


def no_candidates_node(state: GraphState) -> dict:
    """坐标有效但没有查询到任何候选网点时的兜底决策"""
    errors = list(state.get("errors") or [])
    if not errors:
        errors.append("未查询到任何可用网点")

    address_info = state.get("address_info")
    reason_codes = [ReasonCode.NO_SERVICE_COVERAGE.value]
    if address_info is not None and (address_info.geo_confidence or "").lower() == "low":
        reason_codes.append(ReasonCode.ADDRESS_UNCERTAIN.value)

    decision = GraphDecision(
        recommended_station=None,
        candidate_stations=[],
        decision_confidence=0.0,
        manual_review=True,
        reason_codes=reason_codes,
        recommendation_text="未找到可服务该地址的网点，建议确认地址是否在服务范围内，或联系人工客服处理。",
        risk_summary="服务范围数据中未找到覆盖该地址的网点，可能地址超出服务范围或服务数据暂不可用。",
        reasons=[],
        errors=list(dict.fromkeys(errors))
    )
    return {"decision": decision, "errors": errors}
