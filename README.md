# 智链云途

物流微服务与智能体项目。Java 服务通过 OpenFeign 调用 Python FastAPI 服务，网点推荐将地址解析、候选查询、评分、决策和报告组织为 LangGraph 工作流。

![智链云途平台架构图](docs/architecture.png)

## 端侧图片

| 客户端 · 小程序首页静态预览 | 快递员端 · Android 登录页 |
| --- | --- |
| <img src="docs/screenshots/customer-home.png" alt="智链云途客户端首页静态预览" width="300"> | <img src="docs/screenshots/courier-login.png" alt="智链云途快递员端登录页截图" width="300"> |

客户端图片使用本地小程序的首页模板、样式和静态资源渲染，展示寄件和 AI 算运费入口。快递员端图片截自本地 Android 模拟器，账号与密码字段均为空。

### 司机端与管理端

以下流程图按仓库里的司机端和管理端 Web 接口整理。

![司机端运输任务流程图](docs/screenshots/driver-workflow.png)

![管理端物流运营流程图](docs/screenshots/admin-workflow.png)

## 网点推荐运行截图

![智链云途网点推荐离线演示运行截图](docs/run.png)

截图来自随仓库提供的浏览器演示。它用固定候选数据展示模型推荐的 ID 无效时如何回退到规则排名第一的网点。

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

Java 工程使用 JDK 17 和 Maven，Python 依赖声明保存在 `chain-cloud-agent-server/environment.yml`。完整联调需要项目的 Maven 依赖仓库，以及 Nacos、MySQL、Redis、MongoDB、Neo4j、RabbitMQ 和所选智能体调用的外部服务。MongoDB 支撑网点作业范围查询，RabbitMQ 用于部分物流任务和事件。使用本地环境配置 Java 的 Spring profile 和 Python 的 `application.yml`，按对应业务启动服务。

仓库整理自本地项目工作副本，保留可分享的源码快照。环境配置、历史提交、训练数据、模型权重和构建产物由原环境管理。团队来源和可见性仍需在对外展示前确认。
