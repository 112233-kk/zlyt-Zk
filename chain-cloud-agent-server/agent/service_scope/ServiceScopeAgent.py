"""服务范围推荐智能体 (Agent ID: 1007)

职责：
    输入自然语言地址，输出最优网点推荐（推荐网点、候选评分、置信度、原因码、推荐说明）。

设计要点（小白版）：
    1. 入口只做三件事：重置停止标记 -> 跑 LangGraph 工作流 -> 把决策转成 JSON 结构返回；
    2. 工作流内部"代码做确定性计算、大模型做语言理解"，任何一步失败都有兜底，
       最终一定会返回结构完整的 JSON（字段见 graph/domain/models.py 的 GraphDecision）；
    3. 高德 MCP 工具不可用时降级为无工具模式，不影响服务启动；
    4. 非流式智能体，execute() 只做单条 SSE 兜底输出，与其他 1003/1005/1006 智能体一致。
"""
import time
from typing import AsyncIterable, Optional

from langchain_core.language_models import BaseChatModel
from langgraph.graph.state import CompiledStateGraph

from agent.BaseAgent import BaseAgent, STOP_EVENT, format_sse_data, make_sse_event
from agent.mcps import mcp_service
from config import logger
from util import JsonUtil

from .graph import RecommendationGraphBuilder, ScopeWorkflowStopped
from .graph.domain.enums import StationType
from .graph.domain.models import GraphDecision

# 高德 MCP 服务名（与 application.yml 中 mcp-servers.name 保持一致）
AMAP_MCP_SERVER_NAME = "amap_mcp"


class ServiceScopeAgent(BaseAgent):
    """服务范围推荐智能体：地址 -> 服务范围查询 -> 评分 -> 推荐"""

    def __init__(self, provider: str = "openai"):
        self.provider = provider
        self.llm: Optional[BaseChatModel] = None
        self.graph: Optional[CompiledStateGraph] = None
        self.amap_tools = []

    async def init(self):
        """初始化 LLM、高德 MCP 工具与 LangGraph 工作流"""
        self.llm = super().init_llm(self.provider)

        # 1. 获取高德 MCP 工具（失败降级为空列表，不阻断服务启动）
        try:
            self.amap_tools = await mcp_service.get_tools(AMAP_MCP_SERVER_NAME) or []
            if self.amap_tools:
                logger.info(f"【ServiceScopeAgent】绑定高德 MCP 工具 {len(self.amap_tools)} 个: "
                            f"{[tool.name for tool in self.amap_tools]}")
            else:
                logger.warning("【ServiceScopeAgent】高德 MCP 工具不可用，地址分析将以无工具模式运行")
        except Exception as e:
            self.amap_tools = []
            logger.error(f"【ServiceScopeAgent】获取高德 MCP 工具失败: {e}")

        # 2. 构建工作流（只构建一次，请求间复用）
        try:
            self.graph = RecommendationGraphBuilder(
                llm=self.llm,
                amap_tools=self.amap_tools,
                stop_checker=self.is_stop
            ).build()
        except Exception as e:
            # 构建失败时降级为无图，请求阶段返回错误结构，避免拖垮整个服务启动
            logger.error(f"【ServiceScopeAgent】构建推荐工作流失败: {e}")
            self.graph = None

    def id(self) -> int:
        """ServiceScopeAgent 的唯一 ID，用于系统标识"""
        return 1007

    def is_streaming(self) -> bool:
        # 推荐结论为一次性输出，非流式
        return False

    async def execute_one_shot(self, question: str, session_id: str, user_token: str) -> dict:
        """执行网点推荐（一次性输出），对应 POST /chat"""
        # 清除可能残留的停止标记，避免 TTL 内影响新请求
        self.reset_stop(session_id)
        logger.info(f"【ServiceScopeAgent】收到网点推荐请求，session_id={session_id}，地址={question}")
        start_time = time.perf_counter()

        try:
            if self.graph is None:
                raise RuntimeError("服务范围推荐工作流未初始化成功")

            # 初始状态：只需要原始地址、会话ID和站点类型，其余字段由节点逐步填充
            initial_state = {
                "raw_address": question,
                "session_id": session_id,
                "station_type": StationType.ORGANIZATION,
                "errors": []
            }
            result = await self.graph.ainvoke(initial_state)

            decision: Optional[GraphDecision] = result.get("decision")
            if decision is None:
                raise ValueError("工作流未返回推荐决策")

            # 转成 JSON 可序列化字典，并补齐 request_id / errors
            payload = decision.model_dump(mode="json")
            payload["request_id"] = session_id
            payload["errors"] = list(dict.fromkeys(result.get("errors") or []))

            logger.info(f"【ServiceScopeAgent】推荐完成: "
                        f"{payload.get('recommended_station')}，置信度={payload.get('decision_confidence')}，"
                        f"人工审核={payload.get('manual_review')}，总耗时={time.perf_counter() - start_time:.3f}s")
            return payload
        except ScopeWorkflowStopped:
            logger.warning(f"【ServiceScopeAgent】任务已被用户停止，session_id={session_id}")
            return self._fallback_payload(session_id, "任务已被用户停止，未生成推荐结果")
        except Exception as e:
            logger.error(f"【ServiceScopeAgent】网点推荐异常: {e}，总耗时={time.perf_counter() - start_time:.3f}s")
            return self._fallback_payload(session_id, f"服务范围推荐失败: {e}")

    @staticmethod
    def _fallback_payload(session_id: str, message: str) -> dict:
        """异常兜底结构：字段与正常输出完全一致，便于调用方统一解析"""
        decision = GraphDecision(
            recommended_station=None,
            candidate_stations=[],
            decision_confidence=0.0,
            manual_review=True,
            reason_codes=[],
            recommendation_text=message,
            risk_summary=message,
            reasons=[],
            errors=[message]
        )
        payload = decision.model_dump(mode="json")
        payload["request_id"] = session_id
        return payload

    async def execute(self, question: str, session_id: str, user_token: str) -> AsyncIterable[str]:
        """流式执行（兜底），对应 POST /chat/stream，单条返回推荐结果"""
        payload = await self.execute_one_shot(question, session_id, user_token)
        yield make_sse_event(1001, JsonUtil.to_str(payload))
        yield format_sse_data(STOP_EVENT)

    # --- 以下两个方法 ServiceScopeAgent 不支持，会话不需要状态保存 ---

    async def session_detail(self, user_id: int, session_id: str) -> list:
        """ServiceScopeAgent 不进行会话持久化，因此无需实现 session_detail"""
        raise NotImplementedError("暂不提供实现.")

    async def delete_session(self, session_id: str):
        """ServiceScopeAgent 不具备持久化能力，因此无需删除会话"""
        raise NotImplementedError("暂不提供实现.")


# 全局智能体实例，供注册中心引用
service_scope_agent = ServiceScopeAgent()
