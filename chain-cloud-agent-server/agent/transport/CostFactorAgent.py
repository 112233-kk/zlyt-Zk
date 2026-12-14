"""成本因子智能体 (Agent ID: 1006)

职责：
    根据输入的运输路线信息（起终点、距离、收费、历史相似路线样本等），
    结合高德地图 MCP 工具实时查询路线规划/距离/逆地理等地图特征，
    调用 LLM 输出 9 个运输成本影响因子及综合置信度。

设计要点（小白版）：
    1. 绑定高德 MCP 服务的【全部工具】（驾车路线规划、距离测量、逆地理编码、
       地理编码、搜索等），不预设固定名单：MCP 端提供什么就绑什么，
       由 LLM 结合系统提示词按需自行调用，以后 MCP 端新增工具零改动自动可用。
    2. 系统提示词优先从 Nacos 热更新读取（SystemPromptConfig），
       读不到时回退到本文件内置的默认提示词，保证离线也能用。
    3. 输出统一解析为 CostFactorResponse 并做归一化：
       - 9 个因子 float 转换失败一律回退 1.0（1.0 = 无影响）；
       - confidence 收口到 [0, 1]；
       - usedTools 非字符串列表回退空列表。
    4. 失败不向上抛：任何调用/解析异常都返回「全因子 1.0 + 低置信度」的
       保守结论，由 Java 端按低置信度决定是否采纳，不让异常裸奔到 HTTP 层。
    5. MCP 不可用时降级为无工具模式运行，不影响服务启动。
"""
import time
from dataclasses import dataclass, field
from typing import AsyncIterable, Optional

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph.state import CompiledStateGraph

from agent.BaseAgent import (
    BaseAgent,
    STOP_EVENT,
    format_sse_data,
    make_sse_event,
    parse_agent_response,
)
from agent.mcps import mcp_service
from agent.prompts import system_prompt_config
from config import logger
from util import JsonUtil

# 高德 MCP 服务名（与 application.yml 中 mcp-servers.name 保持一致）
AMAP_MCP_SERVER_NAME = "amap_mcp"

# 9 个影响因子字段名（归一化时统一处理）
FACTOR_FIELDS = (
    "regionFactor",               # 区域因子
    "distanceSegmentFactor",      # 距离段因子
    "efficiencyFactor",           # 效率因子
    "tollFactor",                 # 收费因子
    "detourFactor",               # 绕行因子
    "routeComplexityFactor",      # 路线复杂度因子
    "corridorFactor",             # 走廊因子
    "similarityCalibrationFactor",  # 相似路线校准因子
    "accessFactor",               # 通道可达性因子
)

# 系统提示词兜底（Nacos 未配置或不可用时使用）
COST_FACTOR_PROMPT_DEFAULT = """你是"运输成本影响因子分析助手"。根据用户输入的运输路线信息（起终点、距离、收费、历史相似路线样本等），可调用高德地图工具（驾车路线规划、距离测量、逆地理编码等）获取地图特征，分析输出以下 9 个影响因子：

- regionFactor：区域因子（地区经济与路况水平差异）
- distanceSegmentFactor：距离段因子（运输距离所属区间的成本影响）
- efficiencyFactor：效率因子（运输效率损耗）
- tollFactor：收费因子（收费道路占比影响）
- detourFactor：绕行因子（实际路线相对直线距离的绕行程度）
- routeComplexityFactor：路线复杂度因子（路口、转向、道路类型复杂程度）
- corridorFactor：走廊因子（运输走廊成熟度影响）
- similarityCalibrationFactor：相似路线校准因子（与历史相似路线成本的对比校准）
- accessFactor：通道可达性因子（起终点两端可达性影响）

输出格式（必须是 JSON，不要输出 markdown 和多余解释）：
{
  "regionFactor": 1.05,
  "distanceSegmentFactor": 0.97,
  "efficiencyFactor": 1.02,
  "tollFactor": 1.04,
  "detourFactor": 1.03,
  "routeComplexityFactor": 1.01,
  "corridorFactor": 0.99,
  "similarityCalibrationFactor": 1.02,
  "accessFactor": 1.01,
  "confidence": 0.84,
  "usedTools": ["实际调用过的工具名"],
  "reason": "简短说明调价理由，50 字以内"
}

要求：
1. 因子以 1.0 为基准，大于 1 表示成本上调，小于 1 表示下调，一般范围 0.9~1.1
2. confidence 为 0~1 之间的小数，表示整体结论置信度
3. usedTools 列出实际使用过的工具名，未使用任何工具则为空列表
4. 输入信息不足以分析时：所有因子输出 1.00，confidence 不超过 0.5，reason 说明"当前输入缺少充分的地图特征和相似路线样本，因此采用保守输出"
5. 只能输出 JSON"""


@dataclass
class CostFactorResponse:
    """成本影响因子结论（字段均带默认值，缺失时由 _normalize 回填或按保守处理）"""
    regionFactor: float = 1.0                  # 区域因子
    distanceSegmentFactor: float = 1.0         # 距离段因子
    efficiencyFactor: float = 1.0              # 效率因子
    tollFactor: float = 1.0                    # 收费因子
    detourFactor: float = 1.0                  # 绕行因子
    routeComplexityFactor: float = 1.0         # 路线复杂度因子
    corridorFactor: float = 1.0                # 走廊因子
    similarityCalibrationFactor: float = 1.0   # 相似路线校准因子
    accessFactor: float = 1.0                  # 通道可达性因子
    confidence: float = 0.0                    # 综合置信度（0-1）
    usedTools: list = field(default_factory=list)  # 实际使用的工具名列表
    reason: str = ""                           # 结论说明


class CostFactorAgent(BaseAgent):
    """成本因子智能体：输入运输路线信息，输出运输成本影响因子"""

    def __init__(self, provider: str = "openai"):
        self.provider = provider
        self.llm: Optional[BaseChatModel] = None  # LLM 实例
        self.agent: Optional[CompiledStateGraph] = None  # LangChain agent 实例（带高德 MCP 工具）

    async def init(self):
        """初始化 LLM 与 LangChain Agent（绑定高德 MCP 全部工具）"""
        # 统一从 ai.<provider> 配置初始化 LLM（见 BaseAgent.init_llm）
        self.llm = super().init_llm(self.provider)

        # 获取高德 MCP 服务的全部工具，不预设固定名单
        try:
            tools = await mcp_service.get_tools(AMAP_MCP_SERVER_NAME) or []
        except Exception as e:
            logger.error(f"【CostFactorAgent】获取高德 MCP 工具失败: {e}")
            tools = []

        if tools:
            logger.info(f"【CostFactorAgent】绑定高德 MCP 工具 {len(tools)} 个: {[t.name for t in tools]}")
        else:
            logger.warning("【CostFactorAgent】高德 MCP 工具不可用，将以无工具模式运行")

        try:
            self.agent = create_agent(model=self.llm, tools=tools)
        except Exception as e:
            # 创建失败时降级为无 agent，请求阶段按保守结论兜底，避免拖垮整个服务启动
            logger.error(f"【CostFactorAgent】创建 Agent 失败: {e}")
            self.agent = None

    def id(self) -> int:
        """CostFactorAgent 的唯一 ID，用于系统标识"""
        return 1006

    def is_streaming(self) -> bool:
        # 影响因子为一次性结论，非流式
        return False

    def _system_prompt(self) -> str:
        # 优先 Nacos 热更新提示词，读不到则回退内置默认值
        prompt = getattr(system_prompt_config, "chat_cost_factor_message", "")
        return prompt or COST_FACTOR_PROMPT_DEFAULT

    @staticmethod
    def _normalize(response: CostFactorResponse) -> CostFactorResponse:
        """归一化结论：因子转换失败回退 1.0（无影响），置信度收口到 [0,1]"""
        for name in FACTOR_FIELDS:
            try:
                setattr(response, name, float(getattr(response, name)))
            except (TypeError, ValueError):
                setattr(response, name, 1.0)

        try:
            response.confidence = float(response.confidence)
        except (TypeError, ValueError):
            response.confidence = 0.0
        # 收口到 [0, 1]，避免 LLM 输出越界值
        response.confidence = min(max(response.confidence, 0.0), 1.0)

        # usedTools 必须是字符串列表，否则回退空列表
        if not isinstance(response.usedTools, list) or not all(isinstance(t, str) for t in response.usedTools):
            response.usedTools = []

        if not response.reason:
            response.reason = "根据输入信息分析得出"
        return response

    async def execute_one_shot(self, question: str, session_id: str, user_token: str) -> CostFactorResponse:
        """执行成本因子分析（一次性输出），对应 POST /chat"""
        # 清除可能残留的停止标记，避免 TTL 内影响新请求
        self.reset_stop(session_id)
        logger.info(f"【CostFactorAgent】收到成本因子分析请求，session_id={session_id}")
        start_time = time.perf_counter()

        try:
            if self.agent is None:
                raise RuntimeError("成本因子智能体未初始化成功")

            prompts = [
                SystemMessage(content=self._system_prompt()),
                HumanMessage(content=question)
            ]

            logger.info(f"【CostFactorAgent】开始分析影响因子，question={question}")
            result = await self.agent.ainvoke({"messages": prompts})

            response = parse_agent_response(result, CostFactorResponse)
            if response is None:
                raise ValueError("Agent 未返回有效内容")

            response = self._normalize(response)
            logger.info(f"【CostFactorAgent】因子结论: {JsonUtil.to_str(response)}，"
                        f"总耗时={time.perf_counter() - start_time:.3f}s")
            return response
        except Exception as e:
            # 失败不抛出：返回全因子 1.0 + 低置信度的保守结论，由 Java 端按低置信度决定是否采纳
            logger.error(f"【CostFactorAgent】成本因子分析异常: {e}，总耗时={time.perf_counter() - start_time:.3f}s")
            return CostFactorResponse(
                confidence=0.0,
                usedTools=[],
                reason="系统分析异常，采用保守输出"
            )

    async def execute(self, question: str, session_id: str, user_token: str) -> AsyncIterable[str]:
        """流式执行（兜底），对应 POST /chat/stream，单条返回因子结论"""
        response = await self.execute_one_shot(question, session_id, user_token)
        yield make_sse_event(1001, JsonUtil.to_str(response))
        yield format_sse_data(STOP_EVENT)

    # --- 以下两个方法 CostFactorAgent 不支持，会话不需要状态保存 ---

    async def session_detail(self, user_id: int, session_id: str) -> list:
        """CostFactorAgent 不进行会话持久化，因此无需实现 session_detail"""
        raise NotImplementedError("暂不提供实现.")

    async def delete_session(self, session_id: str):
        """CostFactorAgent 不具备持久化能力，因此无需删除会话"""
        raise NotImplementedError("暂不提供实现.")


# 全局智能体实例，供注册中心引用
cost_factor_agent = CostFactorAgent()
