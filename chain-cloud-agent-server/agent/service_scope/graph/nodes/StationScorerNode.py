"""节点3：站点评分

职责（纯代码，不调用大模型）：
    合并"直接覆盖"与"相邻网点"，逐个调用 StationScoreCalculator 打分，
    按总分降序排列，写入 candidates。
"""
from typing import List

from config import logger

from ..GraphState import GraphState, ScopeWorkflowStopped
from ..domain.StationScoreCalculator import StationScoreCalculator
from ..domain.models import CandidateStation


class StationScorerNode:
    """站点评分节点：StationInfo 列表 -> 带评分的候选列表"""

    def __init__(self, calculator: StationScoreCalculator = None, stop_checker=None):
        """
        Args:
            calculator: 评分器（默认使用标准规则）
            stop_checker: 停止检查函数，签名 (session_id) -> bool
        """
        self.calculator = calculator or StationScoreCalculator()
        self.stop_checker = stop_checker

    def _check_stop(self, state: GraphState):
        if self.stop_checker and self.stop_checker(state.get("session_id", "")):
            raise ScopeWorkflowStopped("任务已被用户停止")

    async def process(self, state: GraphState) -> dict:
        """合并并评分所有候选站点"""
        self._check_stop(state)

        # 1. 合并去重：同一网点只保留一次（直接覆盖优先，列表中先放）
        merged = []
        seen_bids = set()
        for station in list(state.get("service_scopes") or []) + list(state.get("adjacent_scopes") or []):
            if station.bid in seen_bids:
                continue
            seen_bids.add(station.bid)
            merged.append(station)

        # 2. 逐个评分
        candidates: List[CandidateStation] = [
            CandidateStation(station=station, score=self.calculator.calculate(station))
            for station in merged
        ]

        # 3. 按总分降序排列，分数相同则距离近的优先
        candidates.sort(
            key=lambda item: (item.score.total_score, -(item.station.distance or 999999)),
            reverse=True
        )

        logger.info(f"【StationScorerNode】评分完成，候选站点 {len(candidates)} 个")
        return {"candidates": candidates}
