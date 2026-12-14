"""登录风控智能体 (Agent ID: 1001)

职责：
    根据用户当前登录信息与历史登录记录，调用 LLM 判断登录风险，
    返回结构化风控结论（riskLevel / needCaptcha / reason）。

设计要点：
    1. 系统提示词优先从 Nacos 热更新读取（SystemPromptConfig），
       读不到时回退到本文件内置的默认提示词，保证离线也能用。
    2. 输入 question 为 JSON 字符串，约定格式：
           {"current": {...}, "history": [...]}
       current 为当前登录信息，history 为历史登录记录列表，
       各字段含义见系统提示词「历史登录数据主要字段」。
    3. 输出按系统提示词约定解析为 LoginRiskResponse。
"""
import time
from dataclasses import dataclass
from typing import AsyncIterable, Optional

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from agent.BaseAgent import BaseAgent, STOP_EVENT, format_sse_data, make_sse_event
from agent.prompts import system_prompt_config
from config import logger
from util import JsonUtil

# 系统提示词兜底（Nacos 未配置或不可用时使用）
SYSTEM_PROMPT_DEFAULT = """##定义

你是一个 **登录安全风控 AI**，需要根据用户当前登录信息与历史登录记录判断登录风险。

历史登录数据主要字段：

- account：账号
- userType：用户类型（1管理员 2快递员 3司机 4用户）
- loginIp：登录IP
- deviceInfo：设备信息
- loginStatus：登录状态（0失败 1成功）
- failReason: 登录失败原因
- loginTime：登录时间

---

## 风险等级

LOW：正常
MEDIUM：需要验证码
HIGH：高风险登录

如果命中多个规则，取最高风险等级。

---

## 风控规则

1. **短时间登录失败**
- 10分钟内失败 ≥5 次 → HIGH
- 10分钟内失败 ≥3 次 → MEDIUM

2. **新IP登录**
- 当前 IP 从未出现 → MEDIUM

3. **新设备登录**
- device_info 从未出现 → MEDIUM

4. **新IP + 新设备**
- 同时出现 → HIGH

5. **IP变化频繁**
- 最近5次成功登录 IP ≥3 个 → MEDIUM

---

## 输出格式（必须是 JSON）
{
  "riskLevel": "LOW | MEDIUM | HIGH",
  "needCaptcha": true | false,
  "reason": "风险原因"
}

规则：
- LOW → needCaptcha = false
- MEDIUM / HIGH → needCaptcha = true
- reason 用中文说明原因，多个原因用逗号分隔

示例：
{"riskLevel": "MEDIUM","needCaptcha": true,"reason": "新IP登录"}"""


@dataclass
class LoginRiskResponse:
    """登录风控结论"""
    riskLevel: str      # 风险等级：LOW / MEDIUM / HIGH
    needCaptcha: bool   # 是否需要验证码
    reason: str         # 风险原因（中文）


class RiskControlAgent(BaseAgent):
    """登录风控智能体：输入登录信息 + 历史记录，输出风控结论"""

    def __init__(self, provider: str = "openai"):
        self.provider = provider
        self.llm: Optional[BaseChatModel] = None

    async def init(self):
        # 统一从 ai.<provider> 配置初始化 LLM（见 BaseAgent.init_llm）
        self.llm = super().init_llm(self.provider)

    def id(self) -> int:
        return 1001

    def is_streaming(self) -> bool:
        # 风控为一次性结论，非流式
        return False

    def _system_prompt(self) -> str:
        # 优先 Nacos 热更新提示词，读不到则回退内置默认值
        prompt = getattr(system_prompt_config, "risk_agent_system_message", "")
        return prompt or SYSTEM_PROMPT_DEFAULT

    @staticmethod
    def _normalize(response: LoginRiskResponse) -> LoginRiskResponse:
        """归一化结论：riskLevel 只允许三档，needCaptcha 严格跟随 riskLevel"""
        level = (response.riskLevel or "").strip().upper()
        if level not in ("LOW", "MEDIUM", "HIGH"):
            level = "HIGH"
        response.riskLevel = level
        response.needCaptcha = level != "LOW"
        return response

    async def _analyze(self, question: str) -> LoginRiskResponse:
        """调用 LLM 分析登录风险并解析为结构化结果"""
        messages = [
            SystemMessage(content=self._system_prompt()),
            HumanMessage(content=question),
        ]
        logger.info(f"【RiskControlAgent】开始调用 LLM 分析登录风险，question={question}")
        result = await self.llm.ainvoke(messages)
        logger.info(f"【RiskControlAgent】LLM 原始输出: {result.content}")
        response = JsonUtil.to_obj(result.content, LoginRiskResponse)
        response = self._normalize(response)
        logger.info(f"【RiskControlAgent】风控结论: riskLevel={response.riskLevel}, needCaptcha={response.needCaptcha}, reason={response.reason}")
        return response

    async def execute_one_shot(self, question: str, session_id: str, user_token: str) -> LoginRiskResponse:
        """非流式执行，对应 POST /chat，返回完整风控结论"""
        # 清除可能残留的停止标记，避免 TTL 内影响新请求
        self.reset_stop(session_id)
        logger.info(f"【RiskControlAgent】收到风控请求，session_id={session_id}")
        start_time = time.perf_counter()
        try:
            response = await self._analyze(question)
            logger.info(f"【RiskControlAgent】风控调用完成，总耗时={time.perf_counter() - start_time:.3f}s")
            return response
        except Exception as e:
            # 失败关闭：解析/调用异常按 HIGH 处理，宁严勿松
            logger.error(f"【RiskControlAgent】风控分析异常: {e}，总耗时={time.perf_counter() - start_time:.3f}s")
            return LoginRiskResponse(riskLevel="HIGH", needCaptcha=True, reason="风控分析异常")

    async def execute(self, question: str, session_id: str, user_token: str) -> AsyncIterable[str]:
        """流式执行（兜底），对应 POST /chat/stream，单条返回风控结论"""
        response = await self.execute_one_shot(question, session_id, user_token)
        yield make_sse_event(1001, JsonUtil.to_str(response))
        yield format_sse_data(STOP_EVENT)

    async def session_detail(self, user_id: int, session_id: str) -> list:
        raise NotImplementedError("风控智能体暂不提供会话详情")

    async def delete_session(self, session_id: str):
        raise NotImplementedError("风控智能体暂不提供会话删除")


# 全局实例，供注册中心引用
risk_control_agent = RiskControlAgent()
