"""站点评分计算器：纯确定性规则，不依赖大模型

评分维度（总分最高 100）：
    服务范围匹配 SERVICE_MATCH  0-40
    距离远近     DISTANCE        5-20
    负载状态     LOAD_STATUS     5-25
    服务质量     SERVICE_QUALITY 5-15
"""
from .enums import DecisionLevel, ServiceMatchType
from .models import StationInfo, StationScore

# 维度名称常量
DIM_SERVICE_MATCH = "SERVICE_MATCH"
DIM_DISTANCE = "DISTANCE"
DIM_LOAD_STATUS = "LOAD_STATUS"
DIM_SERVICE_QUALITY = "SERVICE_QUALITY"

# 总分达到该值视为高置信度（自动采纳）
HIGH_SCORE_THRESHOLD = 80
# 总分低于该值需要人工审核
MIN_TOTAL_SCORE_FOR_AUTO = 60


class StationScoreCalculator:
    """站点评分器：输入 StationInfo，输出各维度得分与总分"""

    def calculate(self, station: StationInfo) -> StationScore:
        """计算单个站点的评分"""
        dimension_scores = {}
        reasons = []

        # 1. 服务范围匹配：直接覆盖 40 分，相邻覆盖 25 分
        if station.match_type == ServiceMatchType.DIRECT:
            dimension_scores[DIM_SERVICE_MATCH] = 40
            reasons.append("网点位于服务范围内")
        else:
            dimension_scores[DIM_SERVICE_MATCH] = 25
            reasons.append("网点为相邻网点")

        # 2. 距离远近：≤1km 20 分，≤3km 15 分，≤5km 10 分，其余 5 分
        distance = station.distance
        if distance is None:
            dimension_scores[DIM_DISTANCE] = 5
            reasons.append("缺少距离信息，距离维度按最低分处理")
        elif distance <= 1:
            dimension_scores[DIM_DISTANCE] = 20
            reasons.append(f"距离约{distance:.1f}公里，距离很近")
        elif distance <= 3:
            dimension_scores[DIM_DISTANCE] = 15
            reasons.append(f"距离约{distance:.1f}公里，距离较近")
        elif distance <= 5:
            dimension_scores[DIM_DISTANCE] = 10
            reasons.append(f"距离约{distance:.1f}公里，距离适中")
        else:
            dimension_scores[DIM_DISTANCE] = 5
            reasons.append(f"距离约{distance:.1f}公里，距离偏远")

        # 3. 负载状态：低(≤30) 25 分，中(31-70) 15 分，高(>70) 5 分
        load = station.load_status
        if load <= 30:
            dimension_scores[DIM_LOAD_STATUS] = 25
            reasons.append("站点负载较低")
        elif load <= 70:
            dimension_scores[DIM_LOAD_STATUS] = 15
            reasons.append("站点负载中等")
        else:
            dimension_scores[DIM_LOAD_STATUS] = 5
            reasons.append("站点负载较高")

        # 4. 服务质量：优质 15 分，普通 10 分，基础 5 分
        quality = station.service_quality or "普通"
        if quality == "优质":
            dimension_scores[DIM_SERVICE_QUALITY] = 15
            reasons.append("服务质量优质")
        elif quality == "基础":
            dimension_scores[DIM_SERVICE_QUALITY] = 5
            reasons.append("服务质量为基础")
        else:
            dimension_scores[DIM_SERVICE_QUALITY] = 10
            reasons.append("服务质量普通")

        total_score = float(sum(dimension_scores.values()))
        return StationScore(
            bid=station.bid,
            total_score=total_score,
            dimension_scores=dimension_scores,
            reasons=reasons
        )

    @staticmethod
    def confidence_for_score(total_score: float) -> float:
        """按总分映射决策置信度：≥80→0.8，≥60→0.6，<60→0.3"""
        if total_score >= HIGH_SCORE_THRESHOLD:
            return DecisionLevel.HIGH.value
        if total_score >= MIN_TOTAL_SCORE_FOR_AUTO:
            return DecisionLevel.MEDIUM.value
        return 0.3

    @staticmethod
    def need_manual_review(total_score: float, geo_confidence: str = None,
                           match_type: ServiceMatchType = None) -> bool:
        """是否必须人工审核：总分过低，或地址置信度低且只是相邻网点覆盖"""
        if total_score < MIN_TOTAL_SCORE_FOR_AUTO:
            return True
        if (geo_confidence or "").lower() == "low" and match_type == ServiceMatchType.ADJACENT:
            return True
        return False
