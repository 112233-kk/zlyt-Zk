"""Token 刷新风控智能体 (Agent ID: 1002)

职责：
    用户刷新 Token 时，根据当前请求信息（IP、地理位置、设备等）
    与历史登录/刷新记录，判断本次刷新是否存在风险，
    返回结构化风控结论（riskLevel / riskScore / reason）。

设计要点（小白版）：
    1. 这个智能体会调用两个「高德地图 MCP 工具」辅助判断：
       - maps_ip_location：根据 IP 查出大概的地理位置
       - maps_distance：计算两个地点之间的距离（判断"异地刷新"）
       工具查不到时不影响主流程，会降级为"无工具"模式继续跑。
    2. 系统提示词优先从 Nacos 热更新读取（SystemPromptConfig），
       读不到时回退到本文件内置的默认提示词，保证离线也能用。
    3. 输出统一归一化：riskLevel 只允许 LOW/MEDIUM/HIGH 三档，
       非法值一律按 HIGH 处理（宁严勿松）。
    4. 失败关闭：任何调用/解析异常都按 HIGH 兜底返回，
       不让异常裸奔到 HTTP 层，也不让风险请求被放行。
"""
import time
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.graph.state import CompiledStateGraph

from agent.BaseAgent import *
from agent.mcps import mcp_service
from agent.prompts import system_prompt_config
from config import logger


class RiskLevel(Enum):
    """风险等级枚举"""
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


@dataclass
class RefreshTokenRiskResponse:
    """登录风险响应"""
    riskLevel: RiskLevel
    riskScore: float
    reason: str


# 系统提示词兜底（Nacos 未配置或不可用时使用）
REFRESH_TOKEN_RISK_PROMPT_DEFAULT = """##定义

你是一个 **Token 刷新安全风控 AI**，需要根据用户当前请求信息与历史登录/刷新记录判断刷新 Token 的风险。

## 风险等级

LOW：正常
MEDIUM：需要二次校验
HIGH：高风险，拒绝或要求重新登录

如果命中多个规则，取最高风险等级。

## 输出格式（必须是 JSON）
{
  "riskLevel": "LOW | MEDIUM | HIGH",
  "riskScore": 0-100 的数字,
  "reason": "风险原因（中文）"
}"""


class RefreshTokenRiskControlAgent(BaseAgent):
    """Token 刷新风控智能体：输入刷新请求信息 + 历史记录，输出风控结论"""

    def __init__(self, provider: str = "openai"):
        self.provider = provider
        self.llm: Optional[BaseChatModel] = None  # LLM 实例
        self.agent: Optional[CompiledStateGraph] = None  # LangChain agent 实例（带 MCP 工具）

    async def init(self):
        """
        初始化 RiskControlAgent：
        1. 创建 LLM 实例
        2. 创建 LangChain Agent
        """
        # 初始化 LLM（统一走 openai-compatible 接口）
        self.llm = super().init_llm(self.provider)

        # 查询高德MCP工具
        ip_tool = await mcp_service.get_tool("maps_ip_location")
        distance_tool = await mcp_service.get_tool("maps_distance")

        # MCP 不可用时 get_tool 返回 None，直接传给 create_agent 会导致初始化异常
        tools = [t for t in (ip_tool, distance_tool) if t is not None]
        if not tools:
            logger.warning("【RefreshTokenRiskControlAgent】高德 MCP 工具不可用，将以无工具模式运行")

        # 通用智能体(包含了2个工具)
        try:
            self.agent = create_agent(
                model=self.llm,
                tools=tools
            )
        except Exception as e:
            # 创建失败时降级为无 agent，请求阶段按 HIGH 兜底，避免拖垮整个服务启动
            logger.error(f"【RefreshTokenRiskControlAgent】创建 Agent 失败: {e}")
            self.agent = None

    async def execute(self, question: str, session_id: str, user_token: str) -> AsyncIterable[str]:
        """流式执行（兜底），对应 POST /chat/stream，单条返回风控结论"""
        response = await self.execute_one_shot(question, session_id, user_token)
        yield make_sse_event(1001, JsonUtil.to_str(response))
        yield format_sse_data(STOP_EVENT)

    @staticmethod
    def _normalize(response: RefreshTokenRiskResponse) -> RefreshTokenRiskResponse:
        """归一化结论：riskLevel 只允许三档，riskScore 强制为数值"""
        level = response.riskLevel
        level = level.value if isinstance(level, RiskLevel) else str(level or "").strip().upper()
        if level not in ("LOW", "MEDIUM", "HIGH"):
            level = "HIGH"
        response.riskLevel = RiskLevel(level)
        try:
            response.riskScore = float(response.riskScore)
        except (TypeError, ValueError):
            response.riskScore = 100.0
        return response

    async def execute_one_shot(self, question: str, session_id: str, user_token: str):
        """非流式执行，对应 POST /chat，返回完整风控结论"""
        # 清除可能残留的停止标记，避免 TTL 内影响新请求
        self.reset_stop(session_id)
        logger.info(f"【RefreshTokenRiskControlAgent】收到刷新风控请求，session_id={session_id}")
        start_time = time.perf_counter()

        # 优先使用 Nacos 热更新提示词，读不到则回退内置默认值
        prompt = system_prompt_config.chat_refresh_token_risk_message or REFRESH_TOKEN_RISK_PROMPT_DEFAULT
        prompts = [
            SystemMessage(prompt),
            HumanMessage(question)
        ]

        try:
            if self.agent is None:
                raise RuntimeError("Agent 未初始化（MCP 工具不可用或初始化失败）")
            logger.info(f"【RefreshTokenRiskControlAgent】开始调用 LLM 分析刷新风险，question={question}")
            result = await self.agent.ainvoke({"messages": prompts})
            response = parse_agent_response(result, RefreshTokenRiskResponse)
            if response is None:
                raise ValueError("Agent 未返回有效内容")
            response = self._normalize(response)
            logger.info(f"【RefreshTokenRiskControlAgent】风控结论: riskLevel={response.riskLevel.value}, "
                        f"riskScore={response.riskScore}, reason={response.reason}，"
                        f"总耗时={time.perf_counter() - start_time:.3f}s")
            return response
        except Exception as e:
            # 失败关闭：解析/调用异常按 HIGH 处理，宁严勿松
            logger.error(f"【RefreshTokenRiskControlAgent】风控分析异常: {e}，总耗时={time.perf_counter() - start_time:.3f}s")
            return RefreshTokenRiskResponse(riskLevel=RiskLevel.HIGH, riskScore=100.0, reason="风控分析异常")

    def is_streaming(self) -> bool:
        return False

    def id(self) -> int:
        """RefreshTokenRiskControlAgent 的唯一 ID，用于系统标识"""
        return 1002

    # --- 以下两个方法 RefreshTokenRiskControlAgent 不支持，会话不需要状态保存 ---


    async def session_detail(self, user_id: int, session_id: str) -> list:
        """RefreshTokenRiskControlAgent 不进行会话持久化，因此无需实现 session_detail"""
        raise NotImplementedError("暂不提供实现.")


    async def delete_session(self, session_id: str):
        """RefreshTokenRiskControlAgent 不具备持久化能力，因此无需删除会话"""
        raise NotImplementedError("暂不提供实现.")


# 全局智能体实例
refresh_token_risk_control_agent = RefreshTokenRiskControlAgent()