# 使用 Bootstrap 5.3 与 Python 服务端渲染

Status: superseded by [ADR 0003](0003-arco-vue-frontend.md)。以下记录旧实现的决定；现有 SSR 入口保留兼容。

MyWellife 需要一套可由不同开发工具复用的页面组件和交互约定。前端采用 Bootstrap 5.3 的预编译资源，随现有 Python 应用同源提供，页面继续由服务端渲染，从而复用模块接入、会话和表单处理，并沿用 [ADR 0001](0001-modular-monolith.md) 的单应用部署方式。各业务模块共享页面布局和组件，项目主题和交互约定见[前端开发约定](../../frontend/README.md)。
