"""节点1：地址分析

职责：
    把用户输入的自然语言地址（可能有错别字、缺门牌号）交给大模型 + 高德 MCP 工具，
    解析成省市区、街道和经纬度，写入 address_info。

设计要点：
    1. 坐标只能来自地图工具，提示词明确禁止模型编造坐标；
    2. 大模型调用失败或返回无法解析时，写入 errors 并返回空坐标，
       由路由把流程导向 error_handler，不抛异常打断整张图；
    3. 提示词优先读 Nacos（system_prompt_config.chat_address_analysis_message），
       读不到则使用本文件内置默认提示词，保证离线可用。
"""
from typing import List, Optional

from langchain.agents import create_agent
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.language_models import BaseChatModel

from agent.BaseAgent import parse_agent_response
from agent.prompts import system_prompt_config
from config import logger

from ..GraphState import GraphState, ScopeWorkflowStopped
from ..domain.models import AddressInfo

# 系统提示词兜底（Nacos 未配置或不可用时使用）
ADDRESS_ANALYSIS_PROMPT_DEFAULT = """你是物流地址解析助手。

你的任务是：把用户输入的地址解析为结构化信息，并给出地图坐标。
如果绑定了高德地图工具，必须优先调用地理编码工具（如 maps_geo）获取经纬度，禁止自己编造坐标。

输出要求：
1. 只能输出 JSON，不要输出 markdown 和多余解释
2. longitude、latitude 必须是数字；无法确定坐标时填 null
3. geo_confidence 只能取 high、medium、low：
   - high：门牌号级或小区级，定位明确
   - medium：道路/街道级，定位基本可用
   - low：只到区县或文本残缺，定位不可靠
4. coordinate_precision 用简短中文说明精度，例如 门牌级、道路级、城市级
5. parsed_province、parsed_city、parsed_district、parsed_street 无法识别时填 null

输出格式固定如下：
{
  "raw_address": "原始地址",
  "parsed_province": "省",
  "parsed_city": "市",
  "parsed_district": "区县",
  "parsed_street": "街道/道路",
  "longitude": 121.612519,
  "latitude": 31.034925,
  "geo_confidence": "high|medium|low",
  "coordinate_precision": "门牌级"
}"""


class AddressAnalysisNode:
    """地址分析节点：自然语言地址 -> AddressInfo（含经纬度）"""

    def __init__(self, llm: BaseChatModel, amap_tools: Optional[List] = None, stop_checker=None):
        """
        Args:
            llm: 大模型实例
            amap_tools: 高德 MCP 工具列表（可能为空，为空时以纯文本方式解析）
            stop_checker: 停止检查函数，签名 (session_id) -> bool
        """
        self.llm = llm
        self.amap_tools = amap_tools or []
        self.stop_checker = stop_checker
        try:
            # 绑定全部高德 MCP 工具：MCP 端提供什么就绑什么，新增工具无需改代码
            self.agent = create_agent(model=self.llm, tools=self.amap_tools)
        except Exception as e:
            logger.error(f"【AddressAnalysisNode】创建 Agent 失败: {e}")
            self.agent = None

    def _system_prompt(self) -> str:
        """优先读 Nacos 热更新提示词，读不到回退内置默认值"""
        prompt = getattr(system_prompt_config, "chat_address_analysis_message", "")
        return prompt or ADDRESS_ANALYSIS_PROMPT_DEFAULT

    def _check_stop(self, state: GraphState):
        """检查用户是否已点击停止；已停止则抛出异常，由 Agent 层统一兜底"""
        if self.stop_checker and self.stop_checker(state.get("session_id", "")):
            raise ScopeWorkflowStopped("任务已被用户停止")

    async def process(self, state: GraphState) -> dict:
        """执行地址分析，返回需要写回状态字典的字段"""
        self._check_stop(state)
        raw_address = (state.get("raw_address") or "").strip()
        errors = list(state.get("errors") or [])

        # 1. 空地址直接返回，交给路由走错误分支
        if not raw_address:
            errors.append("地址为空，无法进行地址分析")
            return {"address_info": AddressInfo(raw_address=""), "errors": errors}

        # 2. Agent 未初始化成功时降级
        if self.agent is None:
            errors.append("地址分析智能体未初始化成功")
            return {"address_info": AddressInfo(raw_address=raw_address), "errors": errors}

        # 3. 调用大模型（可自行决定是否调用高德 MCP 工具）
        try:
            messages = [
                SystemMessage(content=self._system_prompt()),
                HumanMessage(content=raw_address)
            ]
            logger.info(f"【AddressAnalysisNode】开始解析地址: {raw_address}")
            result = await self.agent.ainvoke({"messages": messages})
            address_info = parse_agent_response(result, AddressInfo)
            if address_info is None:
                raise ValueError("地址分析未返回有效内容")
        except ScopeWorkflowStopped:
            raise
        except Exception as e:
            logger.error(f"【AddressAnalysisNode】地址分析失败: {e}")
            errors.append(f"地址分析失败: {e}")
            return {
                "address_info": AddressInfo(raw_address=raw_address, geo_confidence="low"),
                "errors": errors
            }

        # 4. 结果兜底与归一化
        address_info.raw_address = address_info.raw_address or raw_address
        geo_confidence = (address_info.geo_confidence or "").strip().lower()
        address_info.geo_confidence = geo_confidence if geo_confidence in {"high", "medium", "low"} else "medium"

        if not address_info.has_coordinate():
            errors.append("地址解析未获得有效坐标，无法查询服务范围")
            logger.warning(f"【AddressAnalysisNode】未获得有效坐标: {raw_address}")

        logger.info(f"【AddressAnalysisNode】解析结果: 省={address_info.parsed_province}, "
                    f"市={address_info.parsed_city}, 区={address_info.parsed_district}, "
                    f"坐标=({address_info.longitude},{address_info.latitude}), "
                    f"置信度={address_info.geo_confidence}")
        return {"address_info": address_info, "errors": errors}
