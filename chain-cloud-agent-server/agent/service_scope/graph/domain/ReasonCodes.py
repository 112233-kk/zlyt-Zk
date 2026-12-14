"""推荐决策原因码定义"""
from enum import StrEnum


class ReasonCode(StrEnum):
    """推荐结果原因码：用于让调用方按固定枚举解释推荐依据"""
    # 地址位于该站点的服务范围内
    IN_SERVICE_RANGE = "IN_SERVICE_RANGE"
    # 地址位于相邻站点的服务范围内
    ADJACENT_SERVICE_RANGE = "ADJACENT_SERVICE_RANGE"
    # 综合评分最高
    HIGH_SCORE = "HIGH_SCORE"
    # 站点负载状态更优
    BETTER_LOAD_STATUS = "BETTER_LOAD_STATUS"
    # 距离客户最近
    CLOSEST_DISTANCE = "CLOSEST_DISTANCE"
    # 服务质量相当，距离更优
    SIMILAR_SERVICE_QUALITY = "SIMILAR_SERVICE_QUALITY"
    # 低置信度，需人工审核
    MANUAL_REVIEW_REQUIRED = "MANUAL_REVIEW_REQUIRED"
    # 地址解析不精确
    ADDRESS_UNCERTAIN = "ADDRESS_UNCERTAIN"
    # 无直接服务覆盖
    NO_SERVICE_COVERAGE = "NO_SERVICE_COVERAGE"


# 合法原因码集合：用于过滤大模型输出的非法原因码
VALID_REASON_CODES = {code.value for code in ReasonCode}
