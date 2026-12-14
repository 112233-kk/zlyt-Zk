"""节点5：推荐报告生成

职责：
    把结构化决策润色成给最终用户看的中文说明（推荐语、风险说明、理由列表）。
    大模型不可用时，用固定模板兜底，保证输出字段永远不为空、结构永远完整。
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
from ..domain.models import AddressInfo, CandidateStation, GraphDecision, ReportDraft

# 系统提示词兜底（Nacos 未配置或不可用时使用）
REASON_GENERATION_PROMPT_DEFAULT = """你是物流客服文案助手。请根据系统给出的推荐决策和候选网点评分，生成给用户看的推荐说明、风险说明和理由列表。

要求：
1. 只能基于输入中的事实描述，禁止编造网点名称、距离、时长等数据
2. 语言简洁、口语化，面向普通用户，不要出现内部字段名和原因码
3. 地址定位精度低、或需要人工复核时，要明确提示用户补充更详细的地址
4. 只能输出 JSON，不要输出 markdown 和多余解释

输出格式固定如下：
{
  "recommendation_text": "推荐您使用XX网点。该网点位于您的服务范围内，距离约2.3公里。",
  "risk_summary": "地址识别置信度中等，建议提供门牌号等更详细信息。",
  "reasons": ["网点位于您的服务范围内", "距离较近"]
}"""


class ReportGenerationNode:
    """报告生成节点：决策 -> 人类可读的推荐报告"""

    def __init__(self, llm: BaseChatModel, stop_checker=None):
        """
        Args:
            llm: 大模型实例
            stop_checker: 停止检查函数，签名 (session_id) -> bool
        """
        self.llm = llm
        self.stop_checker = stop_checker
        try:
            # 报告生成只做文字润色，不需要工具
            self.agent = create_agent(model=self.llm)
        except Exception as e:
            logger.error(f"【ReportGenerationNode】创建 Agent 失败: {e}")
            self.agent = None

    def _system_prompt(self) -> str:
        prompt = getattr(system_prompt_config, "chat_reason_generation_message", "")
        return prompt or REASON_GENERATION_PROMPT_DEFAULT

    def _check_stop(self, state: GraphState):
        if self.stop_checker and self.stop_checker(state.get("session_id", "")):
            raise ScopeWorkflowStopped("任务已被用户停止")

    async def process(self, state: GraphState) -> dict:
        """润色推荐报告；失败时用模板兜底"""
        self._check_stop(state)
        errors = list(state.get("errors") or [])
        candidates: List[CandidateStation] = state.get("candidates") or []
        address_info: Optional[AddressInfo] = state.get("address_info")
        decision: Optional[GraphDecision] = state.get("decision")

        # 决策缺失时补一个空决策，保证输出结构完整
        if decision is None:
            errors.append("推荐决策缺失，返回空决策")
            decision = GraphDecision(manual_review=True)

        # 1. 只有存在推荐站点时才调用大模型润色（错误/无候选分支直接走模板）
        if decision.recommended_station is not None and self.agent is not None:
            draft = await self._invoke_llm(decision, candidates, address_info, errors)
            if draft is not None:
                decision.recommendation_text = draft.recommendation_text or decision.recommendation_text
                decision.risk_summary = draft.risk_summary or decision.risk_summary
                if draft.reasons:
                    decision.reasons = list(draft.reasons)

        # 2. 空字段用模板补齐
        if not decision.recommendation_text:
            decision.recommendation_text = self._fallback_text(decision, candidates)
        if not decision.risk_summary:
            decision.risk_summary = self._fallback_risk(address_info, decision)
        if not decision.reasons:
            decision.reasons = self._fallback_reasons(decision, candidates)

        # 3. 错误信息去重后写入决策（保持原有顺序）
        decision.errors = list(dict.fromkeys(errors))

        logger.info(f"【ReportGenerationNode】报告生成完成，人工审核={decision.manual_review}")
        return {"decision": decision, "errors": errors}

    async def _invoke_llm(self, decision: GraphDecision, candidates: List[CandidateStation],
                          address_info: Optional[AddressInfo],
                          errors: List[str]) -> Optional[ReportDraft]:
        """调用大模型润色文案，异常时返回 None"""
        facts = {
            "address": {
                "raw_address": address_info.raw_address if address_info else "",
                "geo_confidence": address_info.geo_confidence if address_info else None,
                "coordinate_precision": address_info.coordinate_precision if address_info else None,
            },
            "decision": {
                "recommended_station": decision.recommended_station.model_dump() if decision.recommended_station else None,
                "decision_confidence": decision.decision_confidence,
                "manual_review": decision.manual_review,
                "reason_codes": decision.reason_codes,
                "recommendation_text": decision.recommendation_text,
                "risk_summary": decision.risk_summary,
                "reasons": decision.reasons,
            },
            "candidates": [
                {
                    "station_id": str(item.station.bid),
                    "station_name": item.station.name,
                    "total_score": item.score.total_score,
                    "distance_km": item.station.distance,
                    "load_status": item.station.load_status,
                }
                for item in candidates
            ],
            "errors": errors,
        }

        try:
            messages = [
                SystemMessage(content=self._system_prompt()),
                HumanMessage(content=JsonUtil.to_str(facts))
            ]
            result = await self.agent.ainvoke({"messages": messages})
            return parse_agent_response(result, ReportDraft)
        except ScopeWorkflowStopped:
            raise
        except Exception as e:
            logger.error(f"【ReportGenerationNode】大模型润色失败，使用模板兜底: {e}")
            errors.append(f"报告润色失败，已使用模板: {e}")
            return None

    @staticmethod
    def _find_selected(decision: GraphDecision,
                       candidates: List[CandidateStation]) -> Optional[CandidateStation]:
        """在候选列表中找回推荐站点，用于拼接兜底文案"""
        if decision.recommended_station is None:
            return None
        station_id = decision.recommended_station.station_id
        for item in candidates:
            if str(item.station.bid) == str(station_id):
                return item
        return None

    @classmethod
    def _fallback_text(cls, decision: GraphDecision, candidates: List[CandidateStation]) -> str:
        """推荐语兜底模板"""
        if decision.recommended_station is None:
            return "暂未找到可服务的网点，建议人工确认地址后重试。"
        name = decision.recommended_station.station_name or "推荐网点"
        selected = cls._find_selected(decision, candidates)
        parts = [f"推荐您使用{name}。"]
        if selected is not None:
            if selected.station.match_type.value == 1:
                parts.append("该网点位于您的服务范围内。")
            else:
                parts.append("该网点为您的相邻网点。")
            parts.append(f"综合评分{selected.score.total_score:.0f}分。")
            if selected.station.distance is not None:
                parts.append(f"直线距离约{selected.station.distance:.1f}公里。")
        if decision.manual_review:
            parts.append("该结果建议人工复核后再使用。")
        return "".join(parts)

    @staticmethod
    def _fallback_risk(address_info: Optional[AddressInfo], decision: GraphDecision) -> str:
        """风险说明兜底模板"""
        if address_info is not None and (address_info.geo_confidence or "").lower() == "low":
            return "地址识别置信度较低，定位精度有限，建议补充门牌号、小区名称等更详细信息。"
        if decision.recommended_station is None:
            return "未获得可用服务网点，可能地址超出服务范围或服务数据暂不可用。"
        return "地址解析正常，推荐结果基于服务范围与评分规则生成。"

    @classmethod
    def _fallback_reasons(cls, decision: GraphDecision, candidates: List[CandidateStation]) -> List[str]:
        """推荐理由兜底模板"""
        reasons: List[str] = []
        selected = cls._find_selected(decision, candidates)
        if selected is not None:
            reasons.extend(selected.score.reasons)
        if not reasons:
            reasons.append("按服务范围匹配、距离、负载、服务质量综合评分得出")
        return reasons
