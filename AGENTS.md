# MyWellife 开发入口

本仓库根目录是工作台代码、质量脚本与可发布文件的来源。接手先读 [项目导航](docs/agents/index.md)，核对 Git 工作区、分支、版本与未提交工作。禁止从旧仓库复制工作区或沿用历史验收结论。

- 按 Matt Pocock 工程流程维护[本地规格和工单](docs/agents/triage-labels.md)，产品词汇见 [GLOSSARY](GLOSSARY.md)，架构见 [ADR](docs/adr/)。
- 前端及交互自动加载执行端集中只读的 VibePM，核对当前版本、规则、[页面规格](docs/01-需求与规划/MyWellife前端优化-SRS需求规格说明书-V1.0.md)和[前端约定](frontend/README-DEV.md)。不将本机资源包加入依赖。
- 验证用 [质量入口](docs/quality.md)。交付、Git 操作及敏感信息脱敏检查见[交付流程](docs/delivery.md)。逐次执行全局 git-privacy 检查和本机既有钩子。提交、推送、部署分别核对授权。
