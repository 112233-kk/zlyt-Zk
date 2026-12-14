"""服务范围推荐工作流的枚举定义"""
from enum import Enum, IntEnum


class StationType(IntEnum):
    """站点类型：与 Java 端 ServiceTypeEnum 保持一致"""
    # 机构（营业部/网点）
    ORGANIZATION = 1
    # 快递员
    COURIER = 2


class ServiceMatchType(IntEnum):
    """服务范围匹配类型"""
    # 直接覆盖：地址坐标落在该站点服务多边形内
    DIRECT = 1
    # 相邻覆盖：该站点在直接覆盖站点周边（相交或附近）
    ADJACENT = 2


class DecisionLevel(float, Enum):
    """决策置信度档位"""
    # 高置信度：总分 ≥ 80
    HIGH = 0.8
    # 中置信度：总分 ≥ 60
    MEDIUM = 0.6
    # 低置信度：总分 < 60，需人工审核
    LOW = 0.0
