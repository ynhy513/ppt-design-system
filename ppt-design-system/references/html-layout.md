# HTML 排版与交付

[English](html-layout.en.md) | **简体中文**

Make 输出 HTML、延展编辑器或制作参考/成稿对照页时读取。本规则随 Skill 提供，不要求额外网页开发 Skill、npm 指南 CLI 或外部文档服务。Python、Node 与浏览器/导出的运行要求仍按[运行指南](workflow.md)。

## 先判断布局的边界

| 对象 | 布局约定 |
| --- | --- |
| **幻灯片画布** | 沿用现有渲染器支持的16:9画布、百分比图层坐标与相对容器字号。在可用舞台中整体适配；窄屏不能单独缩小标题、放宽衬底、改图层顺序，或把继承的双栏改成单栏。源稿画幅不同需登记生产适配。另行提供的阅读视图可以重排，但它不是幻灯片或导出页。 |
| **编辑器/播放器外壳** | 工具栏、检查侧栏与导航围绕画布适配。单行控件可用支持换行的 Flexbox，舞台/侧栏区域可用 Grid；控件不能进入导出的幻灯片。保留可见键盘焦点、源/DOM顺序与可用输入控件。沿用现有[编辑器](workflow.md#在编辑页直接导出)，不重写其编辑保存约定。 |
| **对照页或素材图库** | 卡片在窄屏可由两列变一列，卡片内的幻灯片预览保持自身画幅。它是证据页面，不是替代幻灯片渲染器。 |

优先使用自带 Make/重放命令与共享编辑器素材。新增 HTML/CSS 用于已经观察到的缺口，不另建平行渲染器。保留源 tokens 与[继承复验](page-composition.md#检查沿用的标题与强调图层)。

固定幻灯片画布内，`clamp()` 的最小像素字号不能在手机上覆盖已评审的相对画布字阶。需要阅读辅助时提供缩放或独立阅读视图，不能保留旧文字框和衬底，却单独放大标题/正文。

容器单位需要由**幻灯片自身**建立尺寸上下文。仅写 `4cqw` 而没有对应画布容器时，浏览器可能使用视口或更宽的外壳，使字阶与衬底失去比例。每个视口下都应在幻灯片上设置 `container-type: inline-size`；在有内边距的舞台上设置容器并不等价。文字周围不要再建更小的尺寸容器，除非已按该区域单独评审字阶。

```css
.slide { position: relative; inline-size: 100%; aspect-ratio: 16 / 9; container-type: inline-size; }
/* 仅为示例：采用当前设计包已评审的字号与几何。 */
.slide-title { font-size: 4cqw; }
```

## 避免加载跳动、变形与隐藏溢出

- **预留媒体几何。** 已知图片写真实 `width`/`height`，或在加载前给外框设置评审过的 `aspect-ratio`。幻灯片预览用16:9，实际4:3槽才用4:3；不能给所有源图强加16:9。图片使用块级显示以消除行内基线缝隙。`aspect-ratio` 只预留框，不负责选择裁切或还原参考构图。
- **保住主体比例。** 完整角色、示意图或产品使用 `object-fit: contain`。仅在已批准裁切的照片/背景槽用 `cover`，保留焦点位置。`fill` 只用于源稿明确拉伸的表面，不拉伸人物或角色脸。SVG衍生件需将实际渲染器的裁切和绘制顺序与源稿对照，见[素材筛选](element-compilation.md#筛选可复用素材)。
- **允许外壳轨道收缩。** Grid 弹性轨道使用 `minmax(0, 1fr)`；可能被长名称或URL撑开的 Grid/Flex 子项设 `min-inline-size: 0`。图库图注和侧栏正文可以换行，但这不允许给继承的幻灯片标题随意插入断行。普通内容用 `inline-size: 100%`/`max-inline-size` 约束，不在滚动文档中盲用 `100vw`。
- **修溢出的组件。** 不用裁切、省略行或全局 `overflow: hidden` 掩盖幻灯片正文/图表标签。已评审的画布/艺术图裁切和无障碍隐藏文本有各自合理用途。保留渲染器原有的有意裁切，同时用共享审计检查实际文字/数据边界。
- **离线素材随包。** 使用设计包/生产素材路径与现有嵌入命令，不暗中依赖 CDN 脚本、外部字体或交付目录之外的本机路径。字体回退能运行，不代表源字体验收通过。

新对照图库可从以下代码起步；它仅用于**外围网页**，幻灯片的样式仍由当前参考决定：

```css
.comparison-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 24px;
}
.comparison-grid > * { min-inline-size: 0; }
.comparison-grid figcaption { overflow-wrap: anywhere; }
.preview { inline-size: 100%; aspect-ratio: 16 / 9; }
.media-4x3 { inline-size: 100%; aspect-ratio: 4 / 3; }
.media-frame > img {
  display: block;
  inline-size: 100%;
  block-size: 100%;
  object-fit: contain;
}
@media (max-width: 760px) {
  .comparison-grid { grid-template-columns: minmax(0, 1fr); }
}
```

外框同时使用 `media-frame` 与对应画幅 class。只有裁切已批准时才覆盖 `object-fit`/`object-position`；图注放在固定媒体框之外。

## 检查交付的 HTML，不只检查 CSS

1. 最终测量/截图前，等待 `document.fonts.ready` 与图片实际加载/解码；也检查延迟图片加载前的预留框。字体加载稳定不证明目标字库实际使用，仍运行现有实际字体审计。
2. 对生成的静态重放运行 `audit_replay.cjs`，旁边保留现有继承报告/receipt。另在桌面和窄屏实际检查播放器/编辑器：只有一张可见幻灯片，画布比例、标题/衬底比例正确，没有意外页面溢出、裁切、碰撞或阅读顺序变化。图库重排不能改变幻灯片内部几何。
3. 操作导航、文字编辑及任务涉及的受支持图片/数据编辑。另存HTML、清空浏览器状态，再离线打开保存件，核对编辑结果与本地素材。复用共享控件和检查；用户要求自定义播放器时，同样需要真实交互证据，标准渲染器的保证不能自动转移。
4. 所需导出分别验收。HTML布局通过不证明原生PowerPoint可编辑或PDF保真。浏览器或目标软件不可用时，明确保留未验证，而不是把文件存在当通过。

这些检查帮助提高布局可靠性，不证明理解参考或跨模型稳定。仍需对照源稿复核材质、插画辨识度和密度。

### 把交付检查闭合

最终批量起稿使用 `make_deck.py ... --verify-html --node /path/to/node`。`make-report.json` 区分 `draft`、`layout_checked`、`rejected`，实际浏览器结果保留在 `replay-audit.json`。检查失败时退出码为2，诊断文件仍保留。浏览器/Node不可用也不能判通过。布局检查不等于最终视觉或原生Office验收。

标准渲染器自带审计约定。自定义HTML需把页面映射为带 `data-pattern` 的 `main > article`，文字框映射为 `.text[data-layer]`，艺术图层保留 `data-layer`；添加标记时保住源几何。可见但未映射的文字现在会报错，不再因为没量到而通过。将源依据的 `font_size_cqw`、`box`、`rotation`、`canvas_ratio` 留在现有 `inheritance-report.json`；设计包的[继承复验](reproducibility.md#实际交付与必要视觉家族)会为已评审图层自动输出这些值。不能用当前错误CSS的实测值反过来填写期望值。

运行审计、读完整页/图层错误、修正绑定或字阶规则，再重跑；保留失败稿。允许保存用于恢复的可编辑副本，但不能将其称为布局已通过的交付。审计映射与技术通过也不证明角色/材质辨识度已保留。

检查覆盖文字框内所有文字段落，包括后续 span，并拒绝隐藏已确认的正文。已评审的单一字号作用于框内所有文字；源稿刻意混用字号时需要分别评审其表达。PDF导出也沿用重放审计的 receipt/Make 绑定，核对必要固定图片的字节。

## 依据与维护

这是面向演示制作的规则归纳，不是整包复制网页开发Skill。编写环境额外参考了 Modern Web Guidance 的 `css-layout` 与 `responsive-design` 指南；它们是可选的制作辅助，不是运行或安装依赖。Skill内实测的源稿/生产规则优先于通用响应式网页例子。

2026-12-03核对的主要资料：[MDN aspect-ratio](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/aspect-ratio)、[Grid弹性轨道](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Values/flex_value)、[object-fit](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/object-fit)、[字体就绪](https://developer.mozilla.org/en-US/docs/Web/API/FontFaceSet/ready)。添加新API时核对目标浏览器支持；本页不承诺所有浏览器兼容。
