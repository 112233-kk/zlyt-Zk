"""运费计算工具 - 提供运费计算的 LangChain 工具"""
from typing import Optional

from langchain.tools import tool

from config import config_manager, logger
from tools.result import CarriageDTO, build_dataclass
from util import HttpClientUtil, JsonUtil
from util.NacosServiceSelector import NacosServiceSelector


def _compute_carriage_data(url: str, tool_name: str, request_data: dict) -> str:
    """
    通用的运费计算数据请求方法

    Args:
        url: 请求 URL
        tool_name: 工具名称（用于日志）
        request_data: 请求数据

    Returns:
        JSON 字符串：成功时为运费计算结果，失败时为 {"error": "..."}，交由大模型判断
    """
    try:
        # 使用 NacosServiceSelector 选择服务实例并构建 URL
        server_name = config_manager.get("cc.services.carriage")
        full_url = NacosServiceSelector.get_url(server_name, url)
        if not full_url:
            return JsonUtil.to_str({"error": f"服务 {server_name} 无可用实例，运费计算失败"})

        # 发起 HTTP POST 请求计算运费（内部服务不校验用户身份，token 传空串）
        response_data = HttpClientUtil.post(full_url, "", json=request_data)

        logger.debug(f"【Tool】 {tool_name} url={full_url}, request_data={request_data}, response_data={response_data}")

        if not response_data:
            return JsonUtil.to_str({"error": f"运费计算结果为空: {url}"})
        if not isinstance(response_data, dict):
            return JsonUtil.to_str({"error": f"运费计算返回格式异常: {type(response_data).__name__}"})

        # 转换为 CarriageDTO 对象
        carriage_info = build_dataclass(CarriageDTO, response_data)

        # 将结果序列化 json，返回给大模型
        return JsonUtil.to_str(carriage_info)
    except Exception as e:
        logger.error(f"【Tool】 {tool_name} 运费计算失败: {e}")
        return JsonUtil.to_str({"error": f"运费计算失败: {e}"})


@tool
def compute_carriage(
        senderCityId: int,
        receiverCityId: int,
        weight: float,
        *,
        volume: Optional[int] = None,
        measureHigh: Optional[int] = None,
        measureLong: Optional[int] = None,
        measureWidth: Optional[int] = None):
    """
    根据运单信息计算运费

    Args:
        senderCityId: 寄件地址id，市级 (必填)，来自城市识别工具中 level=1 记录的 id
        receiverCityId: 收件地址id，市级 (必填)，来自城市识别工具中 level=1 记录的 id
        weight: 重量，单位kg (必填)
        volume: 体积，单位cm³ (可选，未提供则不传)
        measureHigh: 高，单位cm (可选，未提供则不传)
        measureLong: 长，单位cm (可选，未提供则不传)
        measureWidth: 宽，单位cm (可选，未提供则不传)

    Returns:
        JSON 字符串，包含运费计算结果（失败时为 {"error": "..."}）。包含以下字段：
        - associatedCityList: 关联城市：1-全国，2-京津冀，3-江浙沪，4-川渝，5-黑吉辽
        - computeWeight: 计费重量，单位：kg
        - continuousWeight: 续重价格
        - created: 创建时间
        - expense: 运费
        - firstWeight: 首重价格
        - id: 运费模板id
        - lightThrowingCoefficient: 轻抛系数
        - templateType: 模板类型：1-同城寄，2-省内寄，3-经济区互寄，4-跨省
        - transportType: 运送类型：1-普快，2-特快
        - updated: 更新时间
    """
    try:
        # 构建请求数据，大模型可能传入字符串，这里统一按数值处理
        request_data = {
            "measureHigh": None if measureHigh is None else int(measureHigh),
            "measureLong": None if measureLong is None else int(measureLong),
            "measureWidth": None if measureWidth is None else int(measureWidth),
            "receiverCityId": int(receiverCityId),
            "senderCityId": int(senderCityId),
            "volume": None if volume is None else int(volume),
            "weight": float(weight)
        }
    except (TypeError, ValueError) as e:
        return JsonUtil.to_str({"error": f"运费计算参数非法: {e}"})

    # 移除None值的字段，未提供的可选参数不传给运费服务
    request_data = {k: v for k, v in request_data.items() if v is not None}

    url = "/carriages/compute"
    return _compute_carriage_data(url, "compute_carriage", request_data)
