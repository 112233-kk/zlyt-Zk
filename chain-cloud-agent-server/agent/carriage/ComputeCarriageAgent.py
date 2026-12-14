"""运费计算智能体 (Agent ID: 1003)

职责：
    根据用户自然语言描述（寄件城市、收件城市、重量、可选长宽高/体积），
    调用城市识别工具与运费计算工具，最终输出结构化运费结果。

设计要点：
    1. 系统提示词优先从 Nacos 热更新读取（SystemPromptConfig），
       读不到时回退到本文件内置的默认提示词，保证离线也能用。
    2. 使用 LangChain create_agent 编排两个区域查询工具与一个运费计算工具，
       由模型自行决定工具调用顺序与参数。
    3. 工具内部异常统一返回 {"error": "..."}，由模型按提示词输出 error 结构；
       智能体层再兜底一次，避免异常直接抛到 HTTP 层。
    4. 每条请求入口清理 Redis 停止标记，避免 TTL 内影响新请求。
"""
from dataclasses import dataclass
import time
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
from tools import compute_carriage, query_area_by_merger_name, query_area_by_short_name
from util import JsonUtil


# 系统提示词兜底（Nacos 不可用时使用，与 compute-agent-system-message.txt 保持一致，
# 其中工具名按实际实现修正为 compute_carriage）
COMPUTE_PROMPT_DEFAULT = """你是“运费计算助手”。根据用户自然语言，提取寄件城市、收件城市、重量，以及可选的长宽高或体积信息，调用工具计算运费，并严格输出 JSON。

处理步骤：
1. 提取：
   - 寄件城市
   - 收件城市
   - weight(kg，必填)
   - measureLong/cm、measureWidth/cm、measureHigh/cm（可选）
   - volume/cm³（可选）
2. 调用城市识别工具获取：
   - senderCityId、senderProvinceId
   - receiverCityId、receiverProvinceId
3. 调用 `compute_carriage`，传入：
   - senderCityId
   - receiverCityId
   - weight
   - volume（如有）
   - measureLong（如有）
   - measureWidth（如有）
   - measureHigh（如有）
4. 根据工具返回结果输出 JSON

`compute_carriage` 返回字段重点：
- computeWeight：计费重量
- continuousWeight：续重价格
- expense：运费
- firstWeight：首重价格
- lightThrowingCoefficient：轻抛系数
- templateType：1-同城寄，2-省内寄，3-经济区互寄，4-跨省
- associatedCityList：2-京津冀，3-江浙沪，4-川渝，5-黑吉辽

模板文案：
- templateType=1 → 同城
- templateType=2 → 省内
- templateType=3：
  - associatedCityList含2 → 京津冀经济区
  - associatedCityList含3 → 江浙沪经济区
  - associatedCityList含4 → 川渝经济区
  - associatedCityList含5 → 黑吉辽经济区
  - 否则 → 经济区
- templateType=4 → 跨省

输出格式：
{
  "computeWeight": 21.00,
  "continuousWeight": 5.00,
  "expense": 112.00,
  "firstWeight": 12.00,
  "lightThrowingCoefficient": 6000,
  "info": "京津冀经济区，计费重量21.00kg，首重5元，续重2元，运费112.00元"
}

要求：
- 所有金额和重量字段保留两位小数
- 运费和计费重量以工具返回为准
- 不允许编造城市ID
- 只能输出 JSON
- info输出计费组成

错误时输出：
{
  "error": "错误原因"
}"""


@dataclass
class ComputeResponse:
    """运费计算结果（字段均带默认值：提示词异常分支只输出 error，缺字段时不应报错）"""
    computeWeight: Optional[float] = None          # 计费重量（kg）
    continuousWeight: Optional[float] = None       # 续重价格
    expense: Optional[float] = None                # 运费
    firstWeight: Optional[float] = None            # 首重价格
    lightThrowingCoefficient: Optional[int] = None # 轻抛系数
    info: Optional[str] = None                     # 计费组成说明
    error: Optional[str] = None                    # 异常原因


class ComputeCarriageAgent(BaseAgent):
    """运费计算智能体：自然语言 -> 城市识别 -> 运费计算"""

    def __init__(self, provider: str = "openai"):
        self.provider = provider
        self.llm: Optional[BaseChatModel] = None
        self.agent: Optional[CompiledStateGraph] = None

    async def init(self):
        """初始化 LLM 与 LangChain Agent"""
        self.llm = super().init_llm(self.provider)
        try:
            self.agent = create_agent(
                model=self.llm,
                tools=[query_area_by_merger_name, query_area_by_short_name, compute_carriage]
            )
        except Exception as e:
            # 创建失败时降级为无 agent，请求阶段返回 error 结构，避免拖垮整个服务启动
            logger.error(f"【ComputeCarriageAgent】创建 Agent 失败: {e}")
            self.agent = None

    def id(self) -> int:
        """ComputeCarriageAgent 的唯一 ID，用于系统标识"""
        return 1003

    def is_streaming(self) -> bool:
        return False

    def _system_prompt(self) -> str:
        # 优先 Nacos 热更新提示词，读不到则回退内置默认值
        prompt = getattr(system_prompt_config, "chat_compute_message", "")
        return prompt or COMPUTE_PROMPT_DEFAULT

    async def execute_one_shot(self, question: str, session_id: str, user_token: str) -> ComputeResponse:
        """执行运费计算（一次性输出），对应 POST /chat"""
        # 清除可能残留的停止标记，避免 TTL 内影响新请求
        self.reset_stop(session_id)
        logger.info(f"【ComputeCarriageAgent】收到运费计算请求，session_id={session_id}")
        start_time = time.perf_counter()

        try:
            if self.agent is None:
                raise RuntimeError("运费计算智能体未初始化成功")

            prompts = [
                SystemMessage(content=self._system_prompt()),
                HumanMessage(content=question)
            ]

            logger.info(f"【ComputeCarriageAgent】开始计算运费，question={question}")
            result = await self.agent.ainvoke({"messages": prompts})

            response = parse_agent_response(result, ComputeResponse)
            if response is None:
                raise ValueError("Agent 未返回有效内容")
            if response.error is None and response.expense is None:
                raise ValueError("未获取到运费结果")

            logger.info(f"【ComputeCarriageAgent】运费结果: {JsonUtil.to_str(response)}，"
                        f"总耗时={time.perf_counter() - start_time:.3f}s")
            return response
        except Exception as e:
            logger.error(f"【ComputeCarriageAgent】运费计算异常: {e}，总耗时={time.perf_counter() - start_time:.3f}s")
            return ComputeResponse(error=f"运费计算失败: {e}")

    async def execute(self, question: str, session_id: str, user_token: str) -> AsyncIterable[str]:
        """流式执行（兜底），对应 POST /chat/stream，单条返回运费结果"""
        response = await self.execute_one_shot(question, session_id, user_token)
        yield make_sse_event(1001, JsonUtil.to_str(response))
        yield format_sse_data(STOP_EVENT)

    # --- 以下两个方法 ComputeCarriageAgent 不支持，会话不需要状态保存 ---

    async def session_detail(self, user_id: int, session_id: str) -> list:
        """ComputeCarriageAgent 不进行会话持久化，因此无需实现 session_detail"""
        raise NotImplementedError("暂不提供实现.")

    async def delete_session(self, session_id: str):
        """ComputeCarriageAgent 不具备持久化能力，因此无需删除会话"""
        raise NotImplementedError("暂不提供实现.")


# 全局智能体实例
compute_carriage_agent = ComputeCarriageAgent()
