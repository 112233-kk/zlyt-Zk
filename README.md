# 智链云途

物流微服务与智能体项目。Java 服务通过 OpenFeign 调用 Python FastAPI 服务，网点推荐将地址解析、候选查询、评分、决策和报告组织为 LangGraph 工作流。

![智链云途架构图](docs/architecture.png)

## 运行截图

![智链云途本地演示运行截图](docs/run.png)

截图来自随仓库提供的浏览器演示。它用固定候选数据展示模型推荐 ID 不合法时如何回退到规则排名第一的网点。截图中的地址、站点和分数属于演示数据。

## 30 秒体验

在浏览器打开 [demo/index.html](demo/index.html)。选择「模型返回未知网点」并执行，检查结果是否回退到评分最高的候选。选择「无候选」查看对应的结束状态。演示无需安装依赖，也无需调用模型。

## 源码导航

| 目录 | 内容 | 阅读入口 |
| --- | --- | --- |
| `chain-cloud/` | Java 聚合工程及业务子模块 | `chain-cloud-ms-aigc-service`、`chain-cloud-ms-service-scope-service` |
| `chain-cloud-agent-server/` | Python 智能体服务 | `web/routers/ChatRouter.py`、`agent/service_scope/graph/RecommendationGraphBuilder.py` |
| `chain-cloud-sdn/` | Neo4j 线路查询 | `TransportLineRepositoryImpl.findShortestPath` |

## 项目实现

- 地址解析通过高德 MCP 工具辅助获取坐标。范围查询分别获取直接覆盖和相邻网点。
- 规则从服务范围、距离、负载和服务质量评分。推荐节点校验模型输出的候选 ID，无效时回退到规则排名首位。
- FastAPI 提供非流式、SSE 流式和停止接口。停止标记按智能体 ID 与会话 ID 隔离。
- 线路查询使用 Neo4j 的 `shortestPath`，先按跳数找路径，再汇总该路径的成本。

## 完整链路联调

Java 工程使用 JDK 17 和 Maven，Python 依赖声明保存在 `chain-cloud-agent-server/environment.yml`。完整联调需要项目的 Maven 依赖仓库、Nacos、MySQL、Redis、Neo4j 与所选智能体使用的外部服务。使用本地环境配置 Java 的 Spring profile 和 Python 的 `application.yml`。从对应的 AIGC 模块与 Python 的 `main.py` 启动。仅跟踪单个业务时，逐项启动该业务实际依赖的服务。

仓库整理自本地项目工作副本，保留可分享的源码快照。环境配置、历史提交、训练数据、模型权重和构建产物由原环境管理。团队来源和可见性仍需在对外展示前确认。
