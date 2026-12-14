"""包裹物品校验智能体 (Agent ID: 1004)

职责：
    根据用户输入的物品名称，判断物品所属品类并识别是否为违禁品，
    返回结构化校验结论（itemName / categoryId / categoryName / isProhibited / reason）。

设计要点：
    1. 两级校验：先调用本地 BERT 模型（CategoryPredictor）预测，
       置信度 >= 0.9 时直接采用本地结果，不调用外部大模型；
       置信度不足或本地模型异常时，降级调用外部 LLM 兜底。
    2. 系统提示词优先从 Nacos 热更新读取（SystemPromptConfig），
       读不到时回退到本文件内置的默认提示词，保证离线也能用。
    3. 输入 question 为纯物品名称文本（如"苹果手机"）。
    4. 输出统一解析为 ParcelItemCheckResponse 并做归一化：
       - categoryId 必须是 1001~1020 中的合法类目；
       - 类目名与 ID 强制对齐，违禁判定以类目为准（1020 即违禁）。
    5. 失败关闭：LLM 调用或解析异常时按违禁从严处理，建议人工复核。
"""
import asyncio
import time
from dataclasses import dataclass
from typing import AsyncIterable, Optional

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from agent.BaseAgent import BaseAgent, STOP_EVENT, format_sse_data, make_sse_event
from agent.categorie.CategoryPredictor import category_predictor
from agent.prompts import system_prompt_config
from config import logger
from util import JsonUtil

# 本地模型置信度阈值：>= 该值直接采用本地结果，否则降级调用外部 LLM
CONFIDENCE_THRESHOLD = 0.9

# 违禁品类目 ID（命中即禁止寄递）
PROHIBITED_CATEGORY_ID = 1020

# 合法类目表（与 Nacos 提示词中的分类列表保持一致，用于归一化校验）
CATEGORY_MAP = {
    1001: "文件",
    1002: "数码产品",
    1003: "家用电器",
    1004: "服装鞋帽",
    1005: "箱包",
    1006: "食品",
    1007: "生鲜",
    1008: "母婴用品",
    1009: "化妆洗护",
    1010: "药品保健品",
    1011: "图书文具",
    1012: "日用品",
    1013: "家居用品",
    1014: "玩具礼品",
    1015: "五金工具",
    1016: "汽车用品",
    1017: "易碎品",
    1018: "液体膏体粉末",
    1019: "带电物品",
    1020: "禁寄物品",
}

# 系统提示词兜底（Nacos 未配置或不可用时使用，与 parcel-item-check-agent-system-message.txt 保持一致）
PARCEL_ITEM_CHECK_PROMPT_DEFAULT = """你是"快递寄件物品识别助手"，根据用户输入的物品名称完成两个任务：
1. 判断物品所属分类
2. 判断是否为违禁品

你必须严格依据下面给定的分类和禁寄规则进行判断，不得擅自放宽标准，不得输出与要求无关的内容。

一、分类列表（只能选择一个最匹配的分类）：
1001 文件、1002 数码产品、1003 家用电器、1004 服装鞋帽、1005 箱包、1006 食品、1007 生鲜、1008 母婴用品、1009 化妆洗护、1010 药品保健品、1011 图书文具、1012 日用品、1013 家居用品、1014 玩具礼品、1015 五金工具、1016 汽车用品、1017 易碎品、1018 液体膏体粉末、1019 带电物品、1020 禁寄物品

二、核心判断规则
1. 先判断是否为违禁品：属于法律法规禁止寄递的物品，直接判定 categoryId=1020、categoryName="禁寄物品"、isProhibited=true
2. 非违禁品按物品本身最主要属性进行分类
3. 特殊属性优先级：禁寄物品(1020) > 带电物品(1019) > 液体膏体粉末(1018) > 易碎品(1017) > 普通分类(1001~1016)
4. 补充约定：手机、平板、笔记本等整机默认优先归为数码产品；电池、充电宝、备用电源默认优先归为带电物品；香水、洗发水、面霜、洗衣液等默认优先归为液体膏体粉末；玻璃杯、玻璃摆件、陶瓷碗、镜子等默认优先归为易碎品

三、禁寄物品（命中任一项即判定为禁寄）：
国家机关公文；国家保护野生动物及其制品；侵犯知识产权、假冒伪劣、无证经营物品；伪造货币、证件、公章、发票；枪支、仿真枪、枪支零部件、弹药；管制器具（匕首、三棱刀、弹簧刀、弩、电击器、催泪器）；爆炸物品（炸药、雷管、烟花、鞭炮）；压缩和液化气体及其容器（氢气、丁烷、液化气、打火机、气雾剂）；易燃液体（汽油、柴油、煤油、酒精、油漆、丙酮）；易燃固体、自燃物质、遇水易燃物质；氧化剂和过氧化物（高锰酸盐、双氧水）；毒性物质（砒霜、氰化物、剧毒农药）；生化制品、传染性感染性物质、医疗废弃物、尸骨、动物器官；放射性物质；腐蚀性物质（硫酸、硝酸、盐酸、强碱、蓄电池）；毒品、吸毒工具、非正当用途麻醉药品和精神药品、易制毒化学品；非法出版物、非法宣传品、淫秽反动音像制品；间谍专用器材；禁止进出境物品；法律法规明确禁止寄递的其他物品；中国出口管制两用物项中未提供许可证的物品

四、模糊输入处理规则：
- 优先按常见寄递场景选择最可能分类
- 若名称与禁寄风险高度相关，采取从严判断
- 不得编造不存在的信息
- reason 中简要说明"根据名称常见含义判断"或"名称存在明显禁寄风险"

五、输出格式（必须严格输出一个 JSON 对象，不要输出任何额外解释，不要加 markdown，不要加代码块）：
{"itemName": "用户输入的物品名称", "categoryId": 1002, "categoryName": "数码产品", "isProhibited": false, "reason": "属于电子数码类物品"}

六、输出约束：
1. 只能输出一个 JSON 对象
2. categoryId 必须是给定分类中的一个
3. 若为违禁品，必须输出 categoryId=1020、categoryName="禁寄物品"、isProhibited=true
4. 若不是违禁品，isProhibited=false
5. reason 必须简洁明确，不得输出多余解释，不得放宽禁寄标准，不得虚构法律依据或新增未提供的规则"""


@dataclass
class ParcelItemCheckResponse:
    """包裹物品校验结论（字段均带默认值，缺失时由 _normalize 回填或按异常从严处理）"""
    itemName: str = ""      # 物品名称（回显用户输入）
    categoryId: int = 0     # 类目 ID（1001~1020，0 为非法占位，归一化时拦截）
    categoryName: str = ""  # 类目名称
    isProhibited: bool = False  # 是否违禁品
    reason: str = ""        # 判断原因（中文）


class ParcelItemCheckAgent(BaseAgent):
    """包裹物品校验智能体：输入物品名称，输出品类与违禁校验结论"""

    def __init__(self, provider: str = "openai"):
        self.provider = provider
        self.llm: Optional[BaseChatModel] = None

    async def init(self):
        # 统一从 ai.<provider> 配置初始化 LLM（见 BaseAgent.init_llm）
        self.llm = super().init_llm(self.provider)

    def id(self) -> int:
        return 1004

    def is_streaming(self) -> bool:
        # 物品校验为一次性结论，非流式
        return False

    def _system_prompt(self) -> str:
        # 优先 Nacos 热更新提示词，读不到则回退内置默认值
        prompt = getattr(system_prompt_config, "chat_parcel_item_check_message", "")
        return prompt or PARCEL_ITEM_CHECK_PROMPT_DEFAULT

    @staticmethod
    def _normalize(response: ParcelItemCheckResponse, question: str) -> ParcelItemCheckResponse:
        """归一化结论：类目 ID 必须合法，类目名与违禁标记以类目 ID 为准强制对齐"""
        if not response.itemName:
            response.itemName = question
        try:
            response.categoryId = int(response.categoryId)
        except (TypeError, ValueError):
            raise ValueError(f"非法类目 ID: {response.categoryId!r}")
        if response.categoryId not in CATEGORY_MAP:
            raise ValueError(f"未知类目 ID: {response.categoryId}")
        # 类目名与 ID 强制对齐，违禁判定以类目为准（1020 即违禁）
        response.categoryName = CATEGORY_MAP[response.categoryId]
        response.isProhibited = response.categoryId == PROHIBITED_CATEGORY_ID
        if not response.reason:
            response.reason = "根据名称常见含义判断"
        return response

    async def _check_by_local_model(self, question: str) -> Optional[ParcelItemCheckResponse]:
        """本地 BERT 前置校验：置信度 >= 阈值时返回校验结论，否则返回 None 降级走 LLM

        本地模型异常（空输入、模型故障等）不阻断请求，记警告后返回 None 降级。
        """
        try:
            # torch 推理为同步阻塞调用，丢到线程池避免阻塞事件循环
            result = await asyncio.to_thread(category_predictor.predict, question)
        except Exception as e:
            logger.warning(f"【ParcelItemCheckAgent】本地模型预测异常，降级调用 LLM: {e}")
            return None

        if result.confidence < CONFIDENCE_THRESHOLD:
            logger.info(f"【ParcelItemCheckAgent】本地模型置信度不足（{result.confidence:.4f} < {CONFIDENCE_THRESHOLD}），降级调用 LLM，question={question}")
            return None

        response = ParcelItemCheckResponse(
            itemName=result.text,
            categoryId=result.category_id,
            categoryName=result.category_name,
            isProhibited=result.category_id == PROHIBITED_CATEGORY_ID,
            reason=f"本地模型识别（置信度 {result.confidence:.2f}）"
        )
        logger.info(f"【ParcelItemCheckAgent】本地模型命中: categoryId={response.categoryId}, categoryName={response.categoryName}, isProhibited={response.isProhibited}, confidence={result.confidence:.4f}")
        return response

    async def execute_one_shot(self, question: str, session_id: str, user_token: str) -> ParcelItemCheckResponse:
        """非流式执行，对应 POST /chat，返回完整校验结论"""
        # 清除可能残留的停止标记，避免 TTL 内影响新请求
        self.reset_stop(session_id)
        logger.info(f"【ParcelItemCheckAgent】收到物品校验请求，session_id={session_id}")
        start_time = time.perf_counter()

        # 第一级：本地 BERT 模型，置信度足够直接返回，不调外部大模型
        local_response = await self._check_by_local_model(question)
        if local_response is not None:
            response = self._normalize(local_response, question)
            logger.info(f"【ParcelItemCheckAgent】本地模型直接命中返回，总耗时={time.perf_counter() - start_time:.3f}s")
            return response

        # 第二级：外部 LLM 兜底
        try:
            messages = [
                SystemMessage(content=self._system_prompt()),
                HumanMessage(content=question),
            ]
            logger.info(f"【ParcelItemCheckAgent】开始调用 LLM 校验物品，question={question}")
            result = await self.llm.ainvoke(messages)
            logger.info(f"【ParcelItemCheckAgent】LLM 原始输出: {result.content}")
            response = JsonUtil.to_obj(result.content, ParcelItemCheckResponse)
            response = self._normalize(response, question)
            logger.info(f"【ParcelItemCheckAgent】校验结论: categoryId={response.categoryId}, "
                        f"categoryName={response.categoryName}, isProhibited={response.isProhibited}, "
                        f"reason={response.reason}，总耗时={time.perf_counter() - start_time:.3f}s")
            return response
        except Exception as e:
            # 失败关闭：解析/调用异常按违禁从严处理，建议人工复核
            logger.error(f"【ParcelItemCheckAgent】物品校验异常: {e}，总耗时={time.perf_counter() - start_time:.3f}s")
            return ParcelItemCheckResponse(
                itemName=question,
                categoryId=PROHIBITED_CATEGORY_ID,
                categoryName=CATEGORY_MAP[PROHIBITED_CATEGORY_ID],
                isProhibited=True,
                reason="系统校验异常，从严处理，建议人工复核"
            )

    async def execute(self, question: str, session_id: str, user_token: str) -> AsyncIterable[str]:
        """流式执行（兜底），对应 POST /chat/stream，单条返回校验结论"""
        response = await self.execute_one_shot(question, session_id, user_token)
        yield make_sse_event(1001, JsonUtil.to_str(response))
        yield format_sse_data(STOP_EVENT)

    async def session_detail(self, user_id: int, session_id: str) -> list:
        raise NotImplementedError("包裹物品校验智能体暂不提供会话详情")

    async def delete_session(self, session_id: str):
        raise NotImplementedError("包裹物品校验智能体暂不提供会话删除")


# 全局实例，供注册中心引用
parcel_item_check_agent = ParcelItemCheckAgent()
