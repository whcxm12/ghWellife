# 项目导航

|要确认的事|权威入口|
|---|---|
|当前工作区|在仓库根运行 `git rev-parse --show-toplevel`、`git status -sb` 和 `git log -1 --oneline`。本机工作记录见忽略目录下的 `.scratch/current.md`。新克隆无本机记录时，查询最近审批与交付证据，不能从分支名推断线上版本|
|页面基准|[全站 A 方案](../../frontend/README-DEV.md)，Admin / Vibe Design Pro，Vue 3 + Arco。按[页面 SRS](../01-需求与规划/MyWellife前端优化-SRS需求规格说明书-V1.0.md)及 [ADR 0004](../adr/0004-one-arco-product-frontend.md)核对。旧 Bootstrap 已淘汰，沿革见 [ADR 0002](../adr/0002-bootstrap-server-rendered-frontend.md)|
|开发与运行|修改 [frontend/src](../../frontend/src/) 和 [mywellife](../../mywellife/)。[构建步骤](../../frontend/README.md)生成 mywellife/static/frontend，禁止直接修改构建产物。启动见 [README](../../README.md)|
|需求与进度|按[工单规则](triage-labels.md)查看本地 spec 和 issues，关联[验收矩阵](../quality-matrix.md)。历史私有仓库及其 .scratch、旧开工脚本和 Actions 记录只说明当时状态|
|验证与发布|先读[质量检查](../quality.md)和[交付流程](../delivery.md)。公共源码只提供检查逻辑。实际发布计划、执行器、审批和证据独立私存，缺少对应授权和工具时禁止发布|

本机路径、工具安装、上次公开版本和生产记录保留在私有索引。外部工程技能和历史仓库均不参与业务构建。
