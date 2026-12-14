"""运输机构信息查询工具 - 提供按ID查询机构数据的 LangChain 工具

对应 Java 服务：chain-cloud-ms-transport（原始配置见 application.yml 的 cc.services.transport）
对外接口：
    GET /organs/{id} —— 根据机构ID查询机构详情（名称、经纬度、状态等）
"""
from typing import Optional

from langchain.tools import tool

from config import config_manager, logger
from tools.result import OrganInfo, build_dataclass
from util import HttpClientUtil, JsonUtil
from util.NacosServiceSelector import NacosServiceSelector


def _query_organ_data(url: str, tool_name: str) -> Optional[OrganInfo]:
    """
    通用的机构数据查询方法

    Args:
        url: 请求 URL（例如 /organs/1024981295454874273）
        tool_name: 工具名称（用于日志）

    Returns:
        OrganInfo 对象；服务不可用或返回异常时返回 None
    """
    try:
        # 使用 NacosServiceSelector 选择服务实例并构建完整 URL
        server_name = config_manager.get("cc.services.transport")
        full_url = NacosServiceSelector.get_url(server_name, url)
        if not full_url:
            logger.error(f"【Tool】 {tool_name} 服务 {server_name} 无可用实例")
            return None

        # 发起 HTTP GET 请求获取机构数据（内部服务不校验用户身份，token 传空串）
        response_data = HttpClientUtil.get(full_url, "")
        logger.debug(f"【Tool】 {tool_name} url={full_url}, data={response_data}")

        if not response_data:
            logger.error(f"Failed to fetch organ data from {full_url}")
            return None

        # 兼容两种返回结构：直接返回对象，或 {code, data} 包装
        row = response_data
        if isinstance(response_data, dict) and "data" in response_data:
            row = response_data.get("data")
        if not isinstance(row, dict):
            logger.error(f"【Tool】 {tool_name} 返回格式异常: {type(response_data).__name__}")
            return None

        # 转换为 OrganInfo 对象（过滤 Java 端多返回的字段）
        return build_dataclass(OrganInfo, row)
    except Exception as e:
        logger.error(f"【Tool】 {tool_name} 查询机构失败: {e}")
        return None


def query_organ_info(organ_id) -> Optional[OrganInfo]:
    """
    根据机构ID查询机构信息（供 LangGraph 节点直接调用的纯函数版本）

    Args:
        organ_id: 机构ID

    Returns:
        OrganInfo 对象，失败时返回 None
    """
    return _query_organ_data(f"/organs/{organ_id}", "query_organ_by_id")


@tool
def query_organ_by_id(organ_id: str) -> str:
    """
    根据机构ID查询机构详细信息

    Args:
        organ_id : 机构ID

    Returns:
        JSON 字符串，包含机构信息（失败时为 {"error": "..."}）。机构对象包含以下字段：
        - id: 机构ID
        - name: 机构名称
        - type: 机构类型
        - phone: 联系电话
        - address: 地址信息(JSON格式)，包含省、市、区县信息和详细地址
        - latitude: 纬度
        - longitude: 经度
        - parentId: 父级机构ID
        - managerName: 负责人姓名
        - extra: 扩展信息
        - status: 状态（true表示启用，false表示禁用）
    """
    organ_info = query_organ_info(organ_id)
    if organ_info is None:
        return JsonUtil.to_str({"error": f"未查询到机构信息: {organ_id}"})
    return JsonUtil.to_str(organ_info)
