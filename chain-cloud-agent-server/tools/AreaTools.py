"""行政区域信息查询工具 - 提供按合并名称或简称查询区域数据的 LangChain 工具"""
from urllib.parse import quote

from langchain.tools import tool

from config import config_manager, logger
from tools.result import AreaInfo, build_dataclass
from util import HttpClientUtil, JsonUtil
from util.NacosServiceSelector import NacosServiceSelector


def _query_area_data(url: str, tool_name: str) -> str:
    """
    通用的区域数据查询方法

    Args:
        url: 请求 URL
        tool_name: 工具名称（用于日志）

    Returns:
        JSON 字符串：成功时为区域信息列表，失败时为 {"error": "..."}，交由大模型判断
    """
    try:
        # 使用 NacosServiceSelector 选择服务实例并构建 URL
        server_name = config_manager.get("cc.services.base")
        full_url = NacosServiceSelector.get_url(server_name, url)
        if not full_url:
            return JsonUtil.to_str({"error": f"服务 {server_name} 无可用实例，区域查询失败"})

        # 发起 HTTP GET 请求获取区域数据（内部服务不校验用户身份，token 传空串）
        response_data = HttpClientUtil.get(full_url, "")

        logger.debug(f"【Tool】 {tool_name} url={full_url}, data={response_data}")

        if not response_data:
            return JsonUtil.to_str({"error": f"区域查询结果为空: {url}"})
        if not isinstance(response_data, list):
            return JsonUtil.to_str({"error": f"区域查询返回格式异常: {type(response_data).__name__}"})

        # 转换为 AreaInfo 对象列表
        area_info_list = [build_dataclass(AreaInfo, area_data) for area_data in response_data]

        # 将结果序列化 json，返回给大模型
        return JsonUtil.to_str(area_info_list)
    except Exception as e:
        logger.error(f"【Tool】 {tool_name} 查询失败: {e}")
        return JsonUtil.to_str({"error": f"区域查询失败: {e}"})


@tool
def query_area_by_merger_name(merger_name: str):
    """
    根据合并名称模糊查询行政区域数据。

    Args:
        merger_name: 行政区域合并名称，如 "北京"、"北京,朝阳"（多级名称用英文逗号分隔）

    Returns:
        JSON 字符串，包含区域信息列表（失败时为 {"error": "..."}）。每个区域对象包含以下字段：
        - id: 区域 ID
        - parentId: 父级行政区 ID（当 level=1 时，该值即所属省份 ID）
        - name: 行政名称
        - areaCode: 行政区域编号
        - cityCode: 城市编码
        - mergerName: 合并名称
        - shortName: 简称
        - zipCode: 邮政编码
        - level: 行政区域等级（0: 省级，1: 市级，2: 区级）
        - lng: 经度
        - lat: 纬度
        - pinyin: 拼音
        - first: 首字母

        注意：结果可能包含省/市/区多个级别，以及同名多地记录。
        计算运费需要市级数据：请选择 level=1 的记录，其 id 作为城市 ID，parentId 作为省份 ID；
        若有多条，优先选择名称与用户描述完全匹配的一条。
    """
    url = f"/area/mergerName/{quote(str(merger_name), safe='')}"
    return _query_area_data(url, "query_area_by_merger_name")


@tool
def query_area_by_short_name(short_name: str):
    """
    根据简称获取行政区域详情。

    Args:
        short_name: 行政区域简称，如 "北京"、"上海"

    Returns:
        JSON 字符串，包含区域信息列表（失败时为 {"error": "..."}）。每个区域对象包含以下字段：
        - id: 区域 ID
        - parentId: 父级行政区 ID（当 level=1 时，该值即所属省份 ID）
        - name: 行政名称
        - areaCode: 行政区域编号
        - cityCode: 城市编码
        - mergerName: 合并名称
        - shortName: 简称
        - zipCode: 邮政编码
        - level: 行政区域等级（0: 省级，1: 市级，2: 区级）
        - lng: 经度
        - lat: 纬度
        - pinyin: 拼音
        - first: 首字母

        注意：结果可能包含省/市/区多个级别。计算运费需要市级数据：
        请选择 level=1 的记录，其 id 作为城市 ID，parentId 作为省份 ID。
    """
    url = f"/area/shortName/{quote(str(short_name), safe='')}"
    return _query_area_data(url, "query_area_by_short_name")
