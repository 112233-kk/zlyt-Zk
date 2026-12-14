"""LangGraph 推荐工作流构建器

图结构：
    START
      -> address_analysis（LLM + 高德 MCP）
      -> [有坐标] service_scope_query（代码查 MongoDB 服务范围）
         / [无坐标] error_handler
      -> station_scorer（代码评分）
      -> [有候选] station_recommender（LLM 在候选里选优）
         / [无候选] no_candidates
      -> report_generation（LLM 润色文案）
      -> END
"""
from typing import List, Optional

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph

from config import logger

from .GraphRouters import (
    route_after_address_analysis,
    route_after_recommendation,
    route_after_scoring,
)
from .GraphState import GraphState
from .domain.StationScoreCalculator import StationScoreCalculator
from .nodes import (
    AddressAnalysisNode,
    ReportGenerationNode,
    ServiceScopeQueryNode,
    StationRecommenderNode,
    StationScorerNode,
    error_handler_node,
    no_candidates_node,
)


class RecommendationGraphBuilder:
    """负责把 5 个节点拼装成一张可执行的 LangGraph 图"""

    def __init__(self, llm: BaseChatModel, amap_tools: Optional[List] = None, stop_checker=None):
        """
        Args:
            llm: 大模型实例（地址分析、推荐、报告三个节点复用）
            amap_tools: 高德 MCP 工具列表（地址分析节点使用）
            stop_checker: 停止检查函数，签名 (session_id) -> bool
        """
        self.llm = llm
        self.amap_tools = amap_tools or []
        self.stop_checker = stop_checker

    def build(self):
        """构建并编译工作流；编译结果可复用，不需要每次请求重建"""
        calculator = StationScoreCalculator()

        # 1. 创建节点实例（依赖在这里一次性注入）
        address_node = AddressAnalysisNode(self.llm, self.amap_tools, self.stop_checker)
        query_node = ServiceScopeQueryNode(stop_checker=self.stop_checker)
        scorer_node = StationScorerNode(calculator=calculator, stop_checker=self.stop_checker)
        recommender_node = StationRecommenderNode(self.llm, calculator, self.stop_checker)
        report_node = ReportGenerationNode(self.llm, self.stop_checker)

        # 2. 注册节点
        graph = StateGraph(GraphState)
        graph.add_node("address_analysis", address_node.process)
        graph.add_node("service_scope_query", query_node.process)
        graph.add_node("station_scorer", scorer_node.process)
        graph.add_node("station_recommender", recommender_node.process)
        graph.add_node("report_generation", report_node.process)
        graph.add_node("error_handler", error_handler_node)
        graph.add_node("no_candidates", no_candidates_node)

        # 3. 连接边与条件路由
        graph.add_edge(START, "address_analysis")
        graph.add_conditional_edges(
            "address_analysis",
            route_after_address_analysis,
            {
                "service_scope_query": "service_scope_query",
                "error_handler": "error_handler",
            }
        )
        graph.add_edge("service_scope_query", "station_scorer")
        graph.add_conditional_edges(
            "station_scorer",
            route_after_scoring,
            {
                "station_recommender": "station_recommender",
                "no_candidates": "no_candidates",
            }
        )
        graph.add_conditional_edges(
            "station_recommender",
            route_after_recommendation,
            {"report_generation": "report_generation"}
        )
        # 兜底分支统一汇入报告生成，保证最终输出结构一致
        graph.add_edge("error_handler", "report_generation")
        graph.add_edge("no_candidates", "report_generation")
        graph.add_edge("report_generation", END)

        compiled = graph.compile()
        logger.info("【RecommendationGraphBuilder】服务范围推荐图构建完成")
        return compiled
