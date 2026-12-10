# 非正文内容与图片清理规则

抽取脚本先按结构规则删除高置信度的页面元素，再把仍需判断的段落与图片写入 `cleanup_hints`。处理分段包前按下列规则复核。

## 正文提示框

- 对照原页面的提示框标题、无障碍标签或组件标记，保留说明、注意、提示和警告的类型与边界。Confluence 的提示框及面板输出为带加粗类型标签的 Markdown 引用块。
- 复核其他网页组件时，按原有提示类型将框内各段放入同一引用块，保留原有顺序、标题、链接及列表。普通引文和布局容器按各自结构处理。

## 脚本自动清理

- 结构标签：`script`、`style`、`noscript`、`svg`、`form`、`button`、`iframe`、`nav`、`aside`、`footer`，以及包含 `h1` 的 `header`。
- 可访问性标记：`role="navigation"`、`aria-hidden="true"`。
- 类名或 ID 含以下词元：`share`、`social`、`comment`、`related`、`recommend`、`advert`、`sponsor`、`newsletter`、`subscribe`、`breadcrumb`、`pagination`、`toolbar`、`sidebar`、`more-reading`、`keep-reading`、`read-next`、`post-nav`、`cookie`、`consent`、`popup`、`paywall`、`banner`、`promo`、`byline`、`dateline`、`read-time`、`post-meta`、`entry-meta`、`author-bio`、`tags`、`toc`。
- `data-section` 或 `aria-label` 为 Keep reading、Related、Recommended、Read next、More stories 等标题的区块。
- H1 之前的分类或返回链接；含 `<time>` 或 “N min read” 的 meta 区块。
- 标题为 Related posts、Keep reading、Read next、You might also like 等内容的区块。
- 移动端重复表格、标签胶囊列表、Cloudflare 邮箱保护链接、标题内锚点链接。
- 图片：`data:` 地址、`aria-hidden` 或 `role="presentation"`、1×1 或 2×2 像素、地址或类名含 `pixel`、`beacon`、`tracker`、`spacer`、`avatar`、`logo`、`icon`、`emoji`、`badge`、`sprite`、`favicon`、`gravatar`。

## 文本：丢弃

- 站点导航、菜单、面包屑、分类链接、返回列表链接。
- 作者名、发布日期、更新时间、阅读时长、文章状态、字数、阅读量。
- 分享、收藏、订阅、邮件订阅、评论入口与评论内容。
- 相关阅读、推荐阅读、继续阅读、更多文章、上一篇/下一篇。
- 广告、赞助、推广、Cookie 与隐私同意、弹窗、付费墙提示。
- 分页、工具栏、侧栏、回到顶部。
- 标签胶囊、分类标签、目录或大纲（目录是正文导航的重复）。
- 版权声明、法律声明、站点页脚。
- 作者简介卡片（作者信息已由元数据单独提取）。
- 封面图注与封面图片来源（如文末 `Cover:`、`Cover image:`、`Header image:`、`Hero image:`、`封面：` 等与封面或头图配套的署名、许可证或图源链接）。

## 文本：保留

- 标题与导语；导语与正文首段重复时只保留一处。
- 正文段落、各级标题、列表、引用块、表格、代码块。
- 正文图注、正文图片来源、图表说明（不含封面图注）。
- 脚注、尾注、参考文献、Sources、延伸阅读中带注释的条目。
- 勘误、更新说明、编辑注记。
- 图片中承载内容的替代文字。

## 图片：丢弃

- 追踪像素、透明占位图、1×1 或 2×2 图片。
- 站点图标、作者头像、社交图标、徽标、表情、分享按钮图片。
- 广告创意、赞助商图片、二维码、应用商店徽章。
- 相关文章卡片缩略图、推荐位封面。
- 纯装饰的分隔线、背景纹理、渐变遮罩。
- 同一图片的响应式重复副本。
- `data:` 或 base64 内联图片。
- 位于已删除区块内的图片。
- 替代文字为空或仅为 image、photo、thumbnail、icon、logo 的占位图片。
- 封面图、头图（位于 `<h1>` 之前或正文开头、无正文引用关系的装饰性配图）。

## 图片：保留

- 正文引用的照片、示意图、流程图、架构图、图表、截图。
- 具有描述性替代文字或图注的正文图片。
- 正文以 “Figure 2”“上图”“下图” 明确指向的图片。
- 以图片形式给出、无法转为 LaTeX 的公式；能转换时优先转换。
- 作者肖像：仅在文章内容与作者本人相关时保留。

## 判断顺序

1. 上下文：图注、替代文字、相邻段落是否引用该内容。
2. 位置：开头封面与署名区、结尾推荐区、侧栏通常属于页面框架。
3. 信号：URL、类名、替代文字中的 icon、avatar、thumb、pixel 等词。
4. 不确定时：具有描述性替代文字或图注的图片保留；替代文字笼统、位于导航或推荐区的图片丢弃。

## 一致性

- 删除段落或图片时，同时修改分段包与译文对应段，保持段数、索引与链接数量一致。
- 引用链接、脚注与 Sources 不因清理而删除。
- 无法判断时保留，并在交付说明中列出未处理项。

## 复核清单

- `cleanup_hints` 为空，或每条提示都已按上述规则处理。
- 首段不含分类链接、署名、日期、阅读时长与状态。
- 末段不是推荐阅读或相关文章卡片。
- 每个仅含图片的段落都有保留理由：图注、描述性替代文字或正文引用。
- 来源、图注、脚注与引用链接仍在。
- 删除后重新运行抽取或分段，确认段数与索引仍连续。
