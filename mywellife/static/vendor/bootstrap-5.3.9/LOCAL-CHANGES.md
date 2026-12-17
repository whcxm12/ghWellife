# 同源图片派生样式

`bootstrap.min.css` 与 `LICENSE` 保留上游原件。`bootstrap.csp.min.css` 仅将原件中按首次出现排序的 19 个 `url("data:image/svg+xml,...")` 替换为 `url("icons/icon-NN.svg")`；SVG 是原 URL 逗号后内容的百分号解码字节。其他 CSS 字节不变。更新上游后按此规则重新生成并核对图标路径及内容。

应用加载派生样式，使 Bootstrap 第一次生效时的图片请求符合现有 `default-src 'self'`。后加载的项目主题仍使用原生表单控件，但不能阻止此前已经触发的图片请求。未扩大 CSP，也未修改上游图形或许可证。
