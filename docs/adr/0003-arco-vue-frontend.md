# 前端采用 Vue 3 与 Arco Design Vue

2026-12-10，用户确认前端采用 Vue 3、TypeScript 和 Arco Design Vue，以 Vibe Design Pro Admin「效率协作」母版为视觉与交互基准，采用通栏顶栏、左侧可折叠菜单和右侧内容区。该决定针对下一版替代 [ADR 0002](0002-bootstrap-server-rendered-frontend.md) 的 Bootstrap 与服务端渲染路线，以减少分别实现组件与交互造成的偏差；保留 [ADR 0001](0001-modular-monolith.md) 的 Python 单应用与模块化业务边界。

Vue 负责页面，Python 继续负责业务规则、数据、会话和请求校验；生产由 Python 同源提供预构建的前端资源，无需新增 Node 常驻服务。正式工程位于 `frontend/`，生产入口为配置前缀下的 `app/`，使用同源 JSON 页面与动作接口、会话及 CSRF 校验。构建资源提交在 `mywellife/static/frontend/`，运行包按候选 Git 对象原样收集；Node 只用于开发和构建。正式页面已经覆盖今日计划、任务项目维护、目标、总结、统计、模型与最小模块。旧书签跳转和已停用表单的处理见 [ADR 0004](0004-one-arco-product-frontend.md)。前端开发约定与当前组件入口见 [前端说明](../../frontend/README.md)。

同日用户确认更新后的 A 双栏工作台、摘要卡筛选及详情编辑入口，并批准补齐任务改名、独立任务说明和调整所属项目。这些确认不代表正式应用已迁移或通过验收。
