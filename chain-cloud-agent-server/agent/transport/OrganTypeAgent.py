"""网点类型智能体 (Agent ID: 1005)

职责：
    根据输入的机构信息（名称、ID、父级信息等），判断机构类型，
    返回结构化识别结论（organType / confidence / reason / suggestReview / normalizedName）。

设计要点：
    1. 纯 LLM 分类器，不绑定任何外部工具，输入输出均为文本。
    2. 系统提示词优先从 Nacos 热更新读取（SystemPromptConfig），
       读不到时回退到本文件内置的默认提示词，保证离线也能用。
    3. 输出统一解析为 OrganTypeResponse 并做归一化：
       - organType 仅允许 OLT / TLT / AGENCY / UNKNOWN；
       - confidence 收口到 [0, 1]；
       - UNKNOWN 或置信度不足时强制 suggestReview=true，提示人工复核。
    4. 规则优先 + AI 兜底的置信度阈值判断在 Java 端完成（阈值 0.8），
       Python 端只做格式归一化，不做二次过滤，避免双处阈值行为不一致。
    5. 异常不向上抛出：调用或解析失败时返回 UNKNOWN 结论，由 Java 端跳过处理。
"""
import time
from dataclasses import dataclass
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
from agent.prompts import system_prompt_config
from config import logger
from util import JsonUtil

# 合法机构类型（与提示词输出约束保持一致）
ORGAN_TYPES = {"OLT", "TLT", "AGENCY", "UNKNOWN"}

# 置信度阈值：低于该值时强制建议人工复核（与 Java 端采纳阈值保持一致）
CONFIDENCE_THRESHOLD = 0.8

# 系统提示词兜底（Nacos 未配置或不可用时使用，与 organ-type-agent-system-message.txt 保持一致）
ORGAN_TYPE_PROMPT_DEFAULT = """你是物流组织机构识别助手。

你的唯一任务是：根据输入的机构信息，判断该机构属于以下哪一种类型：
- OLT：一级转运中心
- TLT：二级转运中心
- AGENCY：营业部/网点
- UNKNOWN：无法判断

判断规则优先参考以下经验：
1. 名称后缀为“转运中心”时，通常属于 OLT
2. 名称后缀为“分拣中心”时，通常属于 TLT
3. 名称后缀为“营业部”时，通常属于 AGENCY
4. “分拨中心”通常更接近 TLT
5. “直营网点”“直营网点营业部”“网点”通常更接近 AGENCY
6. 如果信息不足或存在歧义，返回 UNKNOWN

你必须遵守以下要求：
1. 只能输出 JSON
2. 不要输出 markdown，不要输出解释性长文
3. organType 只能是 OLT、TLT、AGENCY、UNKNOWN 之一
4. confidence 必须是 0 到 1 之间的小数
5. reason 必须简洁，控制在 30 个字以内
6. suggestReview 只能是 true 或 false
7. normalizedName 表示你理解后的标准化名称，没有则原样返回
8. 如果把握不足，confidence 降低，并将 suggestReview 设为 true

输出格式固定如下：
{
  "organType": "OLT|TLT|AGENCY|UNKNOWN",
  "confidence": 0.95,
  "reason": "简短原因",
  "suggestReview": false,
  "normalizedName": "标准化名称"
}"""


@dataclass
class OrganTypeResponse:
    """机构类型识别结论（字段均带默认值，缺失时由 _normalize 回填或按未知处理）"""
    organType: str = "UNKNOWN"       # OLT|TLT|AGENCY|UNKNOWN
    confidence: float = 0.0          # 0-1 之间的小数
    reason: str = ""                 # 简短原因，30 字以内
    suggestReview: bool = True       # 是否需要人工复核
    normalizedName: str = ""         # 标准化名称


class OrganTypeAgent(BaseAgent):
    """机构类型识别智能体：输入机构信息，输出机构类型与置信度"""

    def __init__(self, provider: str = "openai"):
        self.provider = provider
        self.llm: Optional[BaseChatModel] = None  # LLM 实例
        self.agent: Optional[CompiledStateGraph] = None  # LangChain agent 实例

    async def init(self):
        """初始化 LLM 与无工具的 LangChain Agent"""
        # 统一从 ai.<provider> 配置初始化 LLM（见 BaseAgent.init_llm）
        self.llm = super().init_llm(self.provider)
        try:
            # 纯分类场景，无需绑定任何外部工具
            self.agent = create_agent(model=self.llm)
        except Exception as e:
            # 创建失败时降级为无 agent，请求阶段返回 UNKNOWN 结论，避免拖垮整个服务启动
            logger.error(f"【OrganTypeAgent】创建 Agent 失败: {e}")
            self.agent = None

    def id(self) -> int:
        """OrganTypeAgent 的唯一 ID，用于系统标识"""
        return 1005

    def is_streaming(self) -> bool:
        # 机构类型识别为一次性结论，非流式
        return False

    def _system_prompt(self) -> str:
        # 优先 Nacos 热更新提示词，读不到则回退内置默认值
        prompt = getattr(system_prompt_config, "chat_organ_type_message", "")
        return prompt or ORGAN_TYPE_PROMPT_DEFAULT

    @staticmethod
    def _normalize(response: OrganTypeResponse, question: str) -> OrganTypeResponse:
        """归一化结论：类型必须合法、置信度收口到 [0,1]，不可靠结果强制建议复核"""
        organ_type = str(response.organType or "").strip().upper()
        response.organType = organ_type if organ_type in ORGAN_TYPES else "UNKNOWN"

        try:
            response.confidence = float(response.confidence)
        except (TypeError, ValueError):
            response.confidence = 0.0
        # 收口到 [0, 1]，避免 LLM 输出越界值
        response.confidence = min(max(response.confidence, 0.0), 1.0)

        if not response.reason:
            response.reason = "根据机构名称判断"
        if not response.normalizedName:
            response.normalizedName = question

        # UNKNOWN 或置信度不足时，必须提示人工复核
        if response.organType == "UNKNOWN" or response.confidence < CONFIDENCE_THRESHOLD:
            response.suggestReview = True
        else:
            response.suggestReview = bool(response.suggestReview)
        return response

    async def execute_one_shot(self, question: str, session_id: str, user_token: str) -> OrganTypeResponse:
        """执行机构类型识别（一次性输出），对应 POST /chat"""
        # 清除可能残留的停止标记，避免 TTL 内影响新请求
        self.reset_stop(session_id)
        logger.info(f"【OrganTypeAgent】收到机构类型识别请求，session_id={session_id}")
        start_time = time.perf_counter()

        try:
            if self.agent is None:
                raise RuntimeError("机构类型识别智能体未初始化成功")

            prompts = [
                SystemMessage(content=self._system_prompt()),
                HumanMessage(content=question)
            ]

            logger.info(f"【OrganTypeAgent】开始识别机构类型，question={question}")
            result = await self.agent.ainvoke({"messages": prompts})

            response = parse_agent_response(result, OrganTypeResponse)
            if response is None:
                raise ValueError("Agent 未返回有效内容")

            response = self._normalize(response, question)
            logger.info(f"【OrganTypeAgent】识别结论: organType={response.organType}, "
                        f"confidence={response.confidence}, suggestReview={response.suggestReview}，"
                        f"总耗时={time.perf_counter() - start_time:.3f}s")
            return response
        except Exception as e:
            # 失败不抛出：返回 UNKNOWN 结论，由 Java 端按无法识别跳过
            logger.error(f"【OrganTypeAgent】机构类型识别异常: {e}，总耗时={time.perf_counter() - start_time:.3f}s")
            return OrganTypeResponse(
                organType="UNKNOWN",
                confidence=0.0,
                reason="系统识别异常，建议人工复核",
                suggestReview=True,
                normalizedName=question
            )

    async def execute(self, question: str, session_id: str, user_token: str) -> AsyncIterable[str]:
        """流式执行（兜底），对应 POST /chat/stream，单条返回识别结论"""
        response = await self.execute_one_shot(question, session_id, user_token)
        yield make_sse_event(1001, JsonUtil.to_str(response))
        yield format_sse_data(STOP_EVENT)

    # --- 以下两个方法 OrganTypeAgent 不支持，会话不需要状态保存 ---

    async def session_detail(self, user_id: int, session_id: str) -> list:
        """OrganTypeAgent 不进行会话持久化，因此无需实现 session_detail"""
        raise NotImplementedError("暂不提供实现.")

    async def delete_session(self, session_id: str):
        """OrganTypeAgent 不具备持久化能力，因此无需删除会话"""
        raise NotImplementedError("暂不提供实现.")


# 全局智能体实例，供注册中心引用
organ_type_agent = OrganTypeAgent()
