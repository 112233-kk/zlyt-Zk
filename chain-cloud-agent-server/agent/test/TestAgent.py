"""测试智能体 (Agent ID: 1011)

目的：
    用最小代码走通一个智能体的完整链路，帮助快速理解项目结构。

链路说明：
    1. 继承 BaseAgent —— 复用统一的 LLM 初始化、SSE 格式化等能力
    2. init() 里调用 init_llm("openai") —— 从 application.yml 的 ai.openai.* 初始化大模型
    3. execute_one_shot() —— 非流式，对应 POST /chat
    4. execute() —— 流式，对应 POST /chat/stream（SSE 输出）
    5. id() —— 唯一 ID，注册到 agent/Agents.py 时使用
"""
import sys
from pathlib import Path

# 直接运行本文件（python agent/test/TestAgent.py）时，sys.path 里是 agent/test 目录而非项目根目录，
# 会导致 `from agent.xxx import ...` 报 No module named 'agent'。这里先把项目根目录加进去。
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from typing import AsyncIterable, Optional

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from agent.BaseAgent import BaseAgent, STOP_EVENT, format_sse_data, make_sse_event


class TestAgent(BaseAgent):
    """最简测试智能体：只把用户问题交给 LLM 并返回回答"""

    SYSTEM_PROMPT = "你是一个用于验证智能体服务是否正常工作的测试助手。"

    def __init__(self, provider: str = "openai"):
        self.provider = provider
        self.llm: Optional[BaseChatModel] = None

    async def init(self):
        # 统一从 ai.<provider> 配置初始化 LLM（见 BaseAgent.init_llm）
        self.llm = super().init_llm(self.provider)

    def id(self) -> int:
        # 新增智能体 ID 需从 1011 开始递增（见 AGENTS.md）
        return 1011

    async def _ask_llm(self, question: str) -> str:
        """构造消息并调用 LLM，返回纯文本回答"""
        messages = [
            SystemMessage(content=self.SYSTEM_PROMPT),
            HumanMessage(content=question),
        ]
        result = await self.llm.ainvoke(messages)
        return result.content

    async def execute_one_shot(self, question: str, session_id: str, user_token: str) -> str:
        """非流式执行，对应 POST /chat，直接返回完整回答"""
        return await self._ask_llm(question)

    async def execute(self, question: str, session_id: str, user_token: str) -> AsyncIterable[str]:
        """流式执行，对应 POST /chat/stream，按 SSE 格式返回"""
        # 清除可能残留的停止标记，避免 TTL 内影响本次请求
        self.reset_stop(session_id)

        messages = [
            SystemMessage(content=self.SYSTEM_PROMPT),
            HumanMessage(content=question),
        ]
        # 边生成边输出，逐块检查停止标记，支持 /chat/stop 提前终止
        async for chunk in self.llm.astream(messages):
            if self.is_stop(session_id):
                break
            if chunk.content:
                yield make_sse_event(1001, chunk.content)  # 1001 表示普通内容事件
        yield format_sse_data(STOP_EVENT)   # 1002 表示结束事件

    async def session_detail(self, user_id: int, session_id: str) -> list:
        raise NotImplementedError("测试智能体暂不提供会话详情")

    async def delete_session(self, session_id: str):
        raise NotImplementedError("测试智能体暂不提供会话删除")


# 全局实例，供注册中心引用
test_agent = TestAgent()


if __name__ == "__main__":
    # 独立调试：无需启动整个 FastAPI 服务，直接调用 LLM
    # 运行前请确保 .env 中已配置 AI_OPENAI_* 相关变量
    import asyncio

    async def main():
        # Windows 控制台默认 GBK 编码，LLM 回复含 emoji（如 ✅）时 print 会抛 UnicodeEncodeError，
        # 这里把标准输出切到 UTF-8。
        sys.stdout.reconfigure(encoding="utf-8")

        await test_agent.init()
        answer = await test_agent.execute_one_shot("你好，介绍一下你自己", "test-session", "test-token")
        print("回答：", answer)

    asyncio.run(main())
