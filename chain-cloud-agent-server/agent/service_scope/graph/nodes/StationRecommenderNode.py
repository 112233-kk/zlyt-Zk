"""节点4：站点推荐

职责：
    1. 把地址信息和候选站点评分整理成"事实"，交给大模型推理并输出推荐草稿；
    2. 代码侧做强制校验：推荐站点必须来自候选列表；低分/低置信度地址强制人工审核；
    3. 大模型不可用或输出非法时，自动回退为"评分最高"的规则推荐，保证接口可用。

注意：
    评分与排序完全由代码决定，大模型只负责在候选里选优和解释，不能编造网点。
"""
from typing import List, Optional

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from agent.BaseAgent import parse_agent_response
from agent.prompts import system_prompt_config
from config import logger
from util import JsonUtil

from ..GraphState import GraphState, ScopeWorkflowStopped
from ..domain.ReasonCodes import VALID_REASON_CODES, ReasonCode
from ..domain.StationScoreCalculator import MIN_TOTAL_SCORE_FOR_AUTO, StationScoreCalculator
from ..domain.enums import ServiceMatchType
from ..domain.models import (
    AddressInfo,
    CandidateStation,
    CandidateStationOut,
    GraphDecision,
    RecommendationDraft,
    RecommendedStationOut,
)

# 系统提示词兜底（Nacos 未配置或不可用时使用）
STATION_FACT_PROMPT_DEFAULT = """你是物流网点推荐助手。系统已经用规则算好了候选网点的评分，你的任务是在候选网点中选择最合适的一个，并解释原因。

必须遵守：
1. 只能从【候选网点】中选择 recommended_bid，禁止编造网点ID
2. 优先选择综合评分高、距离近、负载低、位于服务范围内的网点
3. decision_confidence 是 0~1 的小数，参考评分：总分≥80 给 0.8 以上，≥60 给 0.6 以上，<60 不超过 0.6
4. reason_codes 只能从【可选原因码】中选择，可多选
5. 满足任一条件时 manual_review 必须为 true：
   - 推荐网点总分低于 60
   - 地址 geo_confidence 为 low 且推荐网点只是相邻覆盖
6. 只能输出 JSON，不要输出 markdown 和多余解释

输出格式固定如下：
{
  "recommended_bid": 1024981239465110017,
  "decision_confidence": 0.7,
  "manual_review": false,
  "reason_codes": ["IN_SERVICE_RANGE", "BETTER_LOAD_STATUS"],
  "recommendation_text": "推荐您使用XX网点。",
  "risk_summary": "地址识别存在一定风险。",
  "reasons": ["网点位于您的服务范围内", "网点当前负载较低"]
}"""


class StationRecommenderNode:
    """站点推荐节点：候选项评分 -> 最终决策"""

    def __init__(self, llm: BaseChatModel, calculator: StationScoreCalculator = None, stop_checker=None):
        """
        Args:
            llm: 大模型实例
            calculator: 评分器（用于置信度/人工审核规则）
            stop_checker: 停止检查函数，签名 (session_id) -> bool
        """
        self.llm = llm
        self.calculator = calculator or StationScoreCalculator()
        self.stop_checker = stop_checker
        try:
            # 推荐只做推理，不需要外部工具
            self.agent = create_agent(model=self.llm)
        except Exception as e:
            logger.error(f"【StationRecommenderNode】创建 Agent 失败: {e}")
            self.agent = None

    def _system_prompt(self) -> str:
        prompt = getattr(system_prompt_config, "chat_station_fact_message", "")
        return prompt or STATION_FACT_PROMPT_DEFAULT

    def _check_stop(self, state: GraphState):
        if self.stop_checker and self.stop_checker(state.get("session_id", "")):
            raise ScopeWorkflowStopped("任务已被用户停止")

    async def process(self, state: GraphState) -> dict:
        """执行推荐推理并生成最终决策"""
        self._check_stop(state)
        candidates: List[CandidateStation] = state.get("candidates") or []
        address_info: Optional[AddressInfo] = state.get("address_info")
        errors = list(state.get("errors") or [])

        # 正常情况下路由已保证 candidates 非空，这里再兜一层
        if not candidates:
            errors.append("候选站点为空，无法推荐")
            return {"scored_candidates": [], "errors": errors}

        # 1. 调用大模型生成推荐草稿（失败不影响主流程）
        draft = await self._invoke_llm(candidates, address_info, errors)

        # 2. 选定推荐站点：草稿合法就用草稿，否则用评分最高的
        selected = self._select_candidate(candidates, draft)

        # 3. 生成原因码、人工审核标记、决策置信度（代码强制校验）
        reason_codes = self._build_reason_codes(candidates, selected, draft, address_info)
        manual_review = self._manual_review(selected, address_info, draft)
        if manual_review and ReasonCode.MANUAL_REVIEW_REQUIRED.value not in reason_codes:
            reason_codes.append(ReasonCode.MANUAL_REVIEW_REQUIRED.value)
        decision_confidence = self._confidence(selected, draft, manual_review)

        # 4. 组装最终决策（字段名与文档/Java 端一致）
        decision = GraphDecision(
            recommended_station=RecommendedStationOut(
                station_id=str(selected.station.bid),
                station_name=selected.station.name
            ),
            candidate_stations=[
                CandidateStationOut(
                    station_id=str(item.station.bid),
                    station_name=item.station.name,
                    score=item.score.total_score
                )
                for item in candidates
            ],
            decision_confidence=decision_confidence,
            manual_review=manual_review,
            reason_codes=reason_codes,
            recommendation_text=draft.recommendation_text if draft else "",
            risk_summary=draft.risk_summary if draft else "",
            reasons=list(draft.reasons) if draft else []
        )

        logger.info(f"【StationRecommenderNode】推荐结果: {decision.recommended_station.station_name}"
                    f"(bid={decision.recommended_station.station_id}), "
                    f"置信度={decision.decision_confidence}, 人工审核={decision.manual_review}, "
                    f"原因码={decision.reason_codes}")
        return {"scored_candidates": candidates, "decision": decision, "errors": errors}

    async def _invoke_llm(self, candidates: List[CandidateStation], address_info: Optional[AddressInfo],
                          errors: List[str]) -> Optional[RecommendationDraft]:
        """调用大模型获取推荐草稿，异常时返回 None 并记录错误"""
        if self.agent is None:
            errors.append("推荐智能体未初始化成功，已回退规则评分")
            return None

        facts = {
            "address": {
                "raw_address": address_info.raw_address if address_info else "",
                "longitude": address_info.longitude if address_info else None,
                "latitude": address_info.latitude if address_info else None,
                "geo_confidence": address_info.geo_confidence if address_info else None,
                "coordinate_precision": address_info.coordinate_precision if address_info else None,
            },
            "candidates": [
                {
                    "bid": item.station.bid,
                    "name": item.station.name,
                    "match_type": "DIRECT" if item.station.match_type == ServiceMatchType.DIRECT else "ADJACENT",
                    "distance_km": item.station.distance,
                    "load_status": item.station.load_status,
                    "service_quality": item.station.service_quality,
                    "total_score": item.score.total_score,
                    "dimension_scores": item.score.dimension_scores,
                    "score_reasons": item.score.reasons,
                }
                for item in candidates
            ],
            "reason_code_options": sorted(VALID_REASON_CODES)
        }

        try:
            messages = [
                SystemMessage(content=self._system_prompt()),
                HumanMessage(content=JsonUtil.to_str(facts))
            ]
            result = await self.agent.ainvoke({"messages": messages})
            return parse_agent_response(result, RecommendationDraft)
        except ScopeWorkflowStopped:
            raise
        except Exception as e:
            logger.error(f"【StationRecommenderNode】大模型推荐失败: {e}")
            errors.append(f"大模型推荐失败，已回退规则评分: {e}")
            return None

    @staticmethod
    def _select_candidate(candidates: List[CandidateStation],
                          draft: Optional[RecommendationDraft]) -> CandidateStation:
        """选定推荐站点：草稿中的 bid 必须在候选列表内，否则取评分最高者"""
        if draft is not None and draft.recommended_bid is not None:
            for item in candidates:
                try:
                    if int(draft.recommended_bid) == item.station.bid:
                        return item
                except (TypeError, ValueError):
                    break
        return candidates[0]

    @staticmethod
    def _build_reason_codes(candidates: List[CandidateStation], selected: CandidateStation,
                            draft: Optional[RecommendationDraft],
                            address_info: Optional[AddressInfo]) -> List[str]:
        """生成原因码：先写规则原因，再合并大模型给出的合法原因码"""
        codes: List[str] = []

        def add(code: str):
            if code and code not in codes:
                codes.append(code)

        # 服务范围匹配
        if selected.station.match_type == ServiceMatchType.DIRECT:
            add(ReasonCode.IN_SERVICE_RANGE.value)
        else:
            add(ReasonCode.ADJACENT_SERVICE_RANGE.value)

        # 评分高
        if selected.score.total_score >= 80:
            add(ReasonCode.HIGH_SCORE.value)

        # 距离最近：仅当存在可比较的距离时判断
        distances = [item.station.distance for item in candidates if item.station.distance is not None]
        if distances and selected.station.distance is not None and selected.station.distance <= min(distances):
            add(ReasonCode.CLOSEST_DISTANCE.value)

        # 负载更优：仅当推荐站点负载严格低于其他候选时判断
        other_loads = [item.station.load_status for item in candidates if item.station.bid != selected.station.bid]
        if other_loads and selected.station.load_status < min(other_loads):
            add(ReasonCode.BETTER_LOAD_STATUS.value)

        # 地址不精确
        if address_info is not None and (address_info.geo_confidence or "").lower() == "low":
            add(ReasonCode.ADDRESS_UNCERTAIN.value)

        # 合并大模型输出（只保留合法枚举值）
        if draft is not None:
            for code in draft.reason_codes or []:
                if code in VALID_REASON_CODES:
                    add(code)
        return codes

    def _manual_review(self, selected: CandidateStation, address_info: Optional[AddressInfo],
                       draft: Optional[RecommendationDraft]) -> bool:
        """人工审核：规则条件命中，或大模型主动要求复核"""
        geo_confidence = address_info.geo_confidence if address_info else None
        manual = self.calculator.need_manual_review(
            selected.score.total_score, geo_confidence, selected.station.match_type
        )
        if draft is not None and draft.manual_review:
            manual = True
        return manual

    def _confidence(self, selected: CandidateStation, draft: Optional[RecommendationDraft],
                    manual_review: bool) -> float:
        """决策置信度：取规则与大模型中更保守的值，人工审核时上限 0.6"""
        rule_confidence = self.calculator.confidence_for_score(selected.score.total_score)
        confidence = rule_confidence
        if draft is not None and draft.decision_confidence is not None:
            try:
                llm_confidence = float(draft.decision_confidence)
                confidence = min(rule_confidence, llm_confidence)
            except (TypeError, ValueError):
                confidence = rule_confidence
        if manual_review:
            confidence = min(confidence, 0.6)
        return round(max(0.0, min(1.0, confidence)), 2)
