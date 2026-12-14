# 运行准备与参考证据采集

[English](workflow.en.md) | **简体中文**

在仓库根目录运行以下命令，或用实际的 Skill 安装路径代替 `ppt-design-system`；每次输出目录均须为尚不存在的新路径。使用 Python 3.11 和独立虚拟环境。

```bash
python -m pip install -r requirements-dev.txt
npm ci
npx playwright install chromium
python ppt-design-system/scripts/style_catalog.py reference.pptx --out element-catalog.json
```

若仅使用独立 Skill 副本且不含仓库根目录的 `requirements-dev.txt`，可直接安装 `python-pptx Pillow jsonschema pdfplumber pytest`。扫描记录源稿文件指纹、对象位置、图层、样式和媒体指纹。源稿使用普通 PPTX，支持 1–120 页且文件不超过 200 MB。请结合代表页渲染和[提取指南](style-guide.md)决定保留哪些规则与素材。随后用[生产复用流程](element-compilation.md)编译新稿，并按[复现规范](reproducibility.md)渲染与检查。

遇到空白 PPTX 占位符，查看 `placeholder-type` token。它按来源区分匹配版式和母版文本样式的首级候选字阶、字族、字重、斜体和对齐；可见文字属性仍查 `type`。这些候选不是完整的 PowerPoint 样式计算，落稿时仍要核对实际渲染、字体环境和行距。

`extract_review.py scan` 默认生成源页预览：PPTX 需安装 LibreOffice 与 Poppler，PDF 需安装 Poppler（macOS 执行 `brew install --cask libreoffice` 与 `brew install poppler`；Ubuntu 执行 `sudo apt-get install libreoffice-impress poppler-utils`；可用环境变量 `SOFFICE_BIN` 指定 LibreOffice 可执行文件路径）。缺少依赖或转换失败时退出码为 `2`，只有显式传入 `--no-source-preview` 时才会跳过。

浏览器检查与默认预览图输出使用 Node.js、Playwright 与 Chromium（在仓库根目录执行 `npm ci` 与 `npx playwright install chromium` 后，可用 `node ppt-design-system/scripts/audit_replay.cjs /path/to/replay.html` 检查）。当技能或仓库目录只读时，可在外部独立目录安装 Playwright（`npm install --prefix /path/to/pw-env playwright && npx --prefix /path/to/pw-env playwright install chromium`），再将 `REPLAY_PLAYWRIGHT_PACKAGE` 设为 `/path/to/pw-env/node_modules/playwright`（如需指定已有浏览器可执行文件，同时设置 `REPLAY_CHROMIUM`）。也可以通过这两个环境变量指向已有安装。

参考依赖平涂色场时，用实际单页截图及已审阅区间运行 `python ppt-design-system/scripts/check_color_fields.py color-review.json --out color-report.json`，见[颜色职责与评审格式](color-language.md)。这是按需复验，不改变既有设计包或 Make 命令；没有评审范围时不宣称颜色面积已自动验收。

## 自动生成素材清单和覆盖表

PDF 页有矢量绘制对象时，即使未导出图片流，逐页判断也会保留页级待核对提示。这不是自动插画分割：需看预览区分底色、文字轮廓、展品与贴纸/路径组，单独登记选中组和未解决素材。

```bash
python ppt-design-system/scripts/extract_review.py scan reference.pptx --out extract-scan
python ppt-design-system/scripts/extract_review.py scaffold extract-scan --out draft-pack
python ppt-design-system/scripts/design_replay.py draft-pack --out draft-preview
# 将 draft-pack 精修为正式 design-pack/（清理 draft 状态与 draft- 占位标识）后再打包：
python ppt-design-system/scripts/package_design.py ./design-pack --out ./design-pack.zip
python ppt-design-system/scripts/extract_review.py scaffold DESIGN.md --out /tmp/design-draft
python ppt-design-system/scripts/extract_review.py scan reference.pdf --image-context image-context.json --out extract-with-context
python ppt-design-system/scripts/extract_review.py assess extract-scan --pack baseline.zip --out baseline-review
python ppt-design-system/scripts/extract_review.py assess extract-scan --pack completed.zip \
  --baseline baseline.zip --review decisions.json --out completed-review
```

`scan` 同步输出可视化辅助文件，便于看图挑选素材与核对源稿版式：
- **带编号资产接触表**：输出 `asset-contact-sheets/sheet-01.png` 等与 `asset-contact-sheets/index.json`，将编号、asset ID、导出文件和页码一一对应到接触表及 `asset-inventory.md`。
- **源稿整页预览（默认开启）**：PPTX 经 LibreOffice 转 PDF 后由 Poppler 渲染，PDF 直接经 Poppler 渲染，默认生成 `source-pages/page-01.png` 等源页与 `source-pages/overview.png`。缺少依赖或转换失败时退出码为 `2`；只有显式传入 `--no-source-preview` 时才跳过源页渲染，并在 `component-coverage.json` 记录状态。

`scaffold` 既可读取既有扫描目录（`element-catalog.json` 与 `assets/assets-manifest.json`），也可直接接收 UTF-8 的 `.md`／`.markdown` 规范文件（`DESIGN.md`）；输出目录均须为新路径，输入缺失、来源不一致或输出目录已存在时退出码为 `2`（`status` 为 `"draft"`，草案不能直接交付）：
- **针对 PPTX／PDF 扫描目录**：输出 `design-system.draft.json`、`style-grammar.draft.json`、`baseline-plan.json` 及选中素材与来源证据（`element-catalog.json`、`assets/assets-manifest.json`、`scaffold-report.json`）。选图自动复制最多 `20` 份可 Web 原生渲染的独立嵌入原件（`PNG`、`JPG`／`JPEG`、`WebP`、`SVG`，单份 `<= 8 MiB` 即 `8,388,608` 字节；跳过 `TIFF`、`EMF`、未解码 `BIN` 及需要 PDF 上下文的遮罩流）到 `assets/` 与 `fixed_assets`，优先覆盖第 1 页（封面）最多 `8` 份，再按确定性顺序补足其余名额（不宣称语义识别品牌，`scaffold-report.json` 记录入选与跳过原因）。同时自动预填基础颜色、字体／字阶、页面背景、带真实归一化 `image` 框（`fit`、`position`）和试排文本槽的代表页草案（不复制源文案）、最小合法草案 `style-grammar.draft.json`（含 `draft-` 占位标识）及 `baseline-plan.json`。可直接对草案目录执行 `python ppt-design-system/scripts/design_replay.py draft-pack --out draft-preview`，生成代表页 `replay.html`、`previews/slide-01.png` 等及两列 `previews/overview.png`；草案正文槽仅用于试排，`receipt.json` 会标识为草案。**草案预览仅作看图精修辅助，不等于正式交付或自动视觉批准**：默认保留核心品牌视觉而不要把 `fixed_assets` 清零，需精简多余项、按源类型保留每个 `fixed_assets` 的来源登记——PPTX 保留单图片对象 `evidence`（可沿用 `scaffold` 的 `source-p*-o*`，不要把文字并入）及 `assets/assets-manifest.json` 中的对应原件对象记录，PDF 保留实际 `catalog_refs`（如 `scaffold` 的 `source-p*-image-*` 证据及其引用的 `p*-image-*`，不伪造 PPTX `source-p*-o*` ID）及 `assets/assets-manifest.json` 中匹配的原件或 `derivatives` 登记（沿用既有 `sources`、文件与 hash 规则）——完成语义绑定、按既有正式包结构（`STYLE.md`、`design-system.json`、`element-catalog.json`、`style-grammar.json`、`assets/`）整理，并清理 `draft` 状态和全部 `draft-` 占位标识后再交由 `package_design.py` 校验打包。
- **针对 Markdown 规范（`DESIGN.md`）**：保持原接口——写入 `source.kind="markdown"`、`pages=1`，抽取显式 hex 及可唯一追溯的 `var(--name)`／`{colors.name}` 色值、仅含 `font` 的 `tokens.type` 草案、空骨架 `style-grammar.draft.json` 与从 1 起计的 `evidence.*.lines`／`finding`；排版数值、规则与配方仍须人工补齐（见[Markdown 设计规范](markdown-design.md)）。

两步都输出 `asset-inventory.md`、`component-coverage.md` 和 `component-coverage.json`。用新的输出目录保留每轮结果。扫描阶段同时生成 `element-catalog.json` 和 `assets/assets-manifest.json`，供挑选入包的原件和区域。PPTX 扫描可见幻灯片对象树中的内嵌图，保留对象实例、包内地址和裁切。PDF 按绘制实例导出图流，原件按指纹去重，另记区域、滤镜和解码或掩码依赖。截图只登记整张图的像素证据，后续可登记裁切及重建件。母版独有的对象、链接资源、PDF 矢量绘图和截图内分层需要结合原稿另行审阅。

扫描同时写出 `image-decisions.md` 和 `image-decisions.json`，`assess` 会复制同一来源的扫描结果。报告覆盖所有页，逐对象记录来源图注、建议、理由和不确定项。PDF 初判使用可配对的「IMAGE AT TOP / IMAGE BELOW」或「上图 / 下图」图注及流程线索，PPTX 可按原生图表和表格对象判断重绘。无法配对的图注、截图、语义不明的照片或插画留待看图判断。

`--image-context` 只填**新文稿需要表达的主体**，无需预填处理决定。用原 PDF 的 1 起算物理页码和左上起算的百分比框 `[x, y, width, height]` 把目标关联到源区域。可加 `purpose` 说明用途。必须呈现特定艺术作品时填 `identity_required: true`。目标重叠且无法唯一关联时仍需核对。

```json
{"regions":[{"page":7,"region":[0,0,50,45],"subject":"Gulf Islands National Seashore","purpose":"Show regional orientation"}]}
```

复用建议以主体、原件、裁切和许可都满足为前提。目标主体与图注未匹配时，报告会提醒可能存在别名；它只产生[搜图建议](photo-sourcing.md)，不执行下载或替换。艺术延展、重绘和流程节点也仍需在成稿复核。

默认探测双向闭环和三阶段行动验收。用 `--probe` 指定其他中性语义稿，首轮及补足轮使用同一份。若设计包规定全稿顺序，语义稿也须指定该顺序。扫描表的初始状态是待人工核对。评估通过正式编译器验证现有配方，并记录槽位容量与独立图形绑定。目录和 ZIP 均可输入。待改造或延展的人工判断用章节 ID、目录证据 ID 和一句说明登记。

```json
{"checkpoints":{"decision":"adapt","evidence":["p8-o52"],"note":"沿用阶段带，补行动与验收字段。"}}
```

`decision` 可选 `adapt`、`extend` 或 `pending`。人工判断不能将编译缺口改为填槽通过。把选中资产的 `role` 和 `follows` 补在设计包清单的实例记录中。角色用承载、装饰、可换内容或证据，跟随范围用页面、组件或内容槽。补足后将最新覆盖表并入 `STYLE.md`，测试稿和生成报告作为包外证据。

## 从 PPTX 提取装饰素材

始终保留原始 PPTX，先扫描对象，再用 PDF 或图片预览判断哪些装饰可复用。把预览上的图标、剪贴、纸纹和笔刷对应到目录中的对象 ID。组合对象用 `parent` 找到内嵌图片的子对象。以下命令可单独重导本次选中的对象。工具只收到 PDF 预览时，按 PDF 图流定位，PPTX 原始对象需回源。

```bash
python ppt-design-system/scripts/style_catalog.py reference.pptx --out element-catalog-reviewed.json \
  --assets-out design-pack/assets --asset-object p4-o23 --asset-object p4-o42
```

`assets-manifest.json` 记录源文件指纹、页码、对象、包内地址、裁切和素材指纹。导出保留内嵌文件原始字节，包括透明 PNG、SVG 及其可用的位图备份。用清单把获选素材的文件和使用条件登记到设计包。HTML 复用使用渲染器支持的 PNG、JPEG 或 WebP。原生绘图、整组效果和只有外链的对象可能没有独立媒体。遇到 `no-embedded-image` 时，记录对应对象并按可见结果隔离渲染或重建。

## 设计包交付校验

将源设计包整理为 `STYLE.md`、`design-system.json`、`element-catalog.json`、`style-grammar.json` 和 `assets/`。在 `assets/assets-manifest.json` 记录与设计系统一致的 `source_sha256`。纯图层或纯矢量规则的包也保留清单，可将 `objects` 写为空数组。文稿、分镜、编译报告、换稿和成品 HTML 放在独立的生产目录。

- 原件放进 `assets/`，保留导出清单中的原始 SHA-256。文件名可改，清单路径也要同步。仅有清单记录时，需要回源重新导出。
- 转格式、裁切或合成的渲染件同样放进 `assets/`。在清单的 `derivatives` 中登记 `file`、衍生件 `sha256`、源对象 ID 数组 `sources` 和 `treatment`。如果源材料只能按页定位，可用 `evidence` 数组指向设计系统的证据 ID。PPTX 衍生件引用到可独立导出的图片对象时，清单要登记其原件并一并随包。
- PPTX 固定图片用 `file` 和 `sha256` 标识渲染件，其 `evidence` 须保持单对象图片引用（不要把图片与文字对象合并进同一 `evidence`，可沿用 `scaffold` 已有的 `source-p*-o*` 单对象 `evidence`），且 `assets/assets-manifest.json` 须保留对应原件对象记录。若使用衍生图，还要填 `source_sha256` 指向原始嵌入图片。PDF 固定衍生图按[已审阅的目录与清单关联](reproducibility.md#实际交付与必要视觉家族)登记，省略 `source_sha256`。从原页核对隔离后的素材，并记录位置和处理方法。程序核对 PDF 文件、页数、记录的关联和批准的衍生件字节。原图与衍生图的视觉比对由源稿审阅完成。
- 复用新稿的产品图等内容素材随生产目录交付，通过文稿媒体槽引用。
- 截图素材不够清晰时，按[中英文搜图与授权核对](photo-sourcing.md)寻找高清原件。经核对可随设计包分发的外部照片登记在清单的 `stock_photos`，并在 Make 的图片字段用 `pack:文件名` 调用。仅当前项目可用的照片按实际交付媒介使用，通过 `--assets` 读取，设计包只留槽位与作品链接。

```bash
python ppt-design-system/scripts/package_design.py ./design-pack --out ./design-pack.zip
python ppt-design-system/scripts/package_design.py ./design-pack.zip
python ppt-design-system/scripts/package_design.py examples/minimal-pack
python ppt-design-system/scripts/package_design.py examples/minimal-data-pack --source examples/minimal-data-source.md
python ppt-design-system/scripts/build_copy_map.py examples/minimal-data-manuscript.json \
  --original examples/minimal-data-original.txt --pack examples/minimal-data-pack \
  --out /tmp/minimal-data-copy-map.json
python ppt-design-system/scripts/make_deck.py examples/minimal-data-pack examples/minimal-data-manuscript.json \
  --original examples/minimal-data-original.txt --copy-map examples/minimal-data-copy-map.json \
  --verify-html --out /tmp/minimal-data
```

结构校验除 `references/design-system.schema.json` 外，还接入了 `ppt-design-system/schemas/style-grammar.schema.json` 与 `ppt-design-system/schemas/manuscript.schema.json`。单页最小样例位于 `examples/minimal-pack/`（配合 `examples/minimal-manuscript.json`、`examples/minimal-original.txt`、`examples/minimal-copy-map.json`）；三页原生数据层样例位于 `examples/minimal-data-pack/`（配合外侧 `examples/minimal-data-manuscript.json`、`examples/minimal-data-original.txt`、`examples/minimal-data-copy-map.json` 与 `examples/minimal-data-source.md`，三页依次为原生 `BAR_CLUSTERED` 柱状图、带标记原生折线 `LINE_MARKERS` 与表格，用 `path` + `data_path` 映射原文；也可把第三条命令换成上一步生成的 `/tmp/minimal-data-copy-map.json` 并指定新输出目录验证等价的 `layout_checked` 结果）。**有比较或趋势数据时须优先使用原生 `kind: "chart"`，不得用多个 `box` 矩形拼假柱图。**

命令检查目录、语法、素材指纹及登记的来源链接。正式打包前须按既有包结构整理、完成语义绑定并清理 `draft` 状态与全部 `draft-` 占位标识；若直接提交未清理的草案，命令会列出残留项、退出码为 `2` 且不生成 ZIP。当来源为 PPTX／PDF、源目录与清单记录至少 `3` 份支持 Web 格式的不同嵌入原件（按完整源目录与同套格式、去重和排序规则统计，不因草案只复制 `<= 20` 份／`<= 8 MiB` 而放宽），且完整 `pattern`（含其引用的 `motif`）没有用 `image` 图层实际引用对应源 `fixed_assets` 时，目录与 ZIP 校验均直接拒包（写出 ZIP 前退出码 `2`），报告 `Source artwork reuse required`、有效原件计数、原因、`Top source assets`（最多 5 个并标出对象与出现页数）、`scaffold` 命令提示及豁免字段说明；仅定义 token、只声明 `required_fixed_assets` 或使用无来源图片均无法通过门禁。若确实主动舍弃全部源素材，须在 `design-system.json` 顶层填写具体非占位的 `"source_asset_waiver": "<理由>"`（去空白后须有实质内容，纯标点、纯文件名、`TODO` 等占位无效，理由相关性仍需人工复核；按冻结接口只有这一明确入口，不在 `STYLE.md` 随意说明充当豁免）。少于 `3` 份有效原件或非 PPTX／PDF 来源保持既有行为。明确传入 `--source DESIGN.md` 且 `source.kind == "markdown"` 时会核对原始 SHA-256 并检查源色板与无衬线体系一致性（报 `markdown-color` / `markdown-font`，退出码 `2`，除非逐 token 一对一绑定 `extended` 及源行号证据；无衬线门禁仅在源明确无衬线且无衬线声明时执行，省略 `--source` 保持旧调用兼容）。`--out` 遇到已存在的 `.zip` 会拒绝覆盖（退出码 `2`，需先删除旧包或换新路径）。通过后生成以 `design-pack/` 为唯一根目录的 ZIP。核对原 PPTX 或 PDF 时，在重放命令传入 `--source`。

五类精准打包诊断均会给出精确 ID、字段路径、当前值与修正提示（均退出 `2`）：
- **evidence 范围与跨页引用**：`evidence/<id>/region` 写出 box 并要求落在 `0–100` 源画布内；`evidence/<id>/catalog_refs/<index>` 写出引用 ID 与两个页码。
- **recipe 关系不匹配**：`Incompatible element` 指出 recipe、pattern 和绑定层，并列出 `elements/<id>/relations`、实际关系与 `recipes/<id>/relation`。
- **元素延展缺说明**：`Explain the extension on element` 指出 `elements/<id>/change` 及绑定层，要求补写具体调整。
- **原生数据描边**：`Unknown stroke token` 定位 chart/table 图层与 `patterns/<id>/layers/<index>/stroke`（须从 `tokens/colors` 选 ID，线宽用 `weight` 绑定）。
- **图片必需字段**：`Invalid fields` 定位图片图层与缺失或非法字段，要求补写 `position: [x, y]`（`0–100` 百分比）与 `fit: "cover" | "contain" | "fill"`。

## 原文与可见文案对照

先从能编译成完整分镜的设计包（目录或 ZIP）与用户原始 UTF-8 文案（`original.txt`）自动生成 `copy-map.json` 草案，再用 `check_manuscript_copy.py` 核验：

```bash
python ppt-design-system/scripts/build_copy_map.py manuscript.json \
  --original original.txt --pack design-pack --out copy-map.json
python ppt-design-system/scripts/check_manuscript_copy.py manuscript.json --pack design-pack \
  --original original.txt --copy-map copy-map.json --out copy-report.json
python ppt-design-system/scripts/check_manuscript_copy.py manuscript.json --pack design-pack \
  --original original.txt --copy-map copy-map.json \
  --html out/deck.html --html out/replay.html --pptx out/deck.pptx \
  --approval copy-approval.json --out out/copy-report.json
```

`build_copy_map.py` 要求传入新的 `--out` 路径（若文件已存在则退出 `2`），对相同输入逐字节确定性生成 `version: 1` 的 `copy-map.json`（成功退出 `0`，输入／编译／输出错误退出 `2`）。覆盖范围包括 `path`、`path + data_path` 与固定模板 `page + layers`（空白目标、图片路径、空数据与装饰下划线控制不入图），按 checker 相同的换行／Unicode 空白折叠、全半角与半角浊音规范化匹配连续子串：规范化长度较长的目标优先，同长度按编译后的页面、图层与数据遍历顺序取最早未占用完整出现（每个原文出现最多分给一个目标）；找不到完整匹配即标为 `"origin": "added"`，未匹配原文保留为互不重叠的未引用片段。遇到重复或歧义片段应人工复核修改 map——生成成功**不是**批准且不会产出批准文件，仍须交给 `check_manuscript_copy.py` 复验（零差异才可自动通过，新增或遗漏仍停留在 `draft` 等待披露与人工批准）。

普通文案或产物核对命令不变；当独立复验由 `--inheritance-review` 制作或编辑流程生成的 `edits.json` 时，应同时传入同一份可选 `--inheritance-review` 文件，避免信任补丁自报 base：

```bash
python ppt-design-system/scripts/check_manuscript_copy.py manuscript.json --pack design-pack.zip \
  --original original.txt --copy-map copy-map.json \
  --edits edits.json --inheritance-review inherited-layout.json \
  --html out/deck.html --pptx out/deck.pptx \
  --approval copy-approval.json --out out/copy-report.json
```

仅当重放或复验由 `--inheritance-review` 生成的**旧格式**继承补丁 `edits.json` 时（普通调用与新格式补丁无需此参数），`check_manuscript_copy.py`、`make_deck.py` 与 `serve_deck.py` 均支持可选 `--legacy-review-sha256`，且必须同时传入 `--edits` 与同一份原 `--inheritance-review`。该摘要必须来自独立保存的验收记录、不可改历史归档或可信方保存的原始 `inherited-layout.json` 副本；补丁自报或现场计算当前待验证文件的哈希均不能单独证明来源，缺独立原始摘要或摘要不匹配时不能当作已验证。校验通过时，程序会核对摘要、执行既有继承检查并重算旧 base，同时保留原补丁字节与旧 `copy-approval.json` 绑定（不会自动生成批准）。

向 `check_manuscript_copy.py` 传入 `--html` 时也会调用 Node 与 Playwright/Chromium（同样读取 `--node`、`REPLAY_PLAYWRIGHT_PACKAGE` 与 `REPLAY_CHROMIUM`）。

- `copy-map.json`（`version: 1`）将 `original.txt` 拆为互不重叠的 `fragments`，必须覆盖原文中的每个非空白 Unicode 字符（允许开头、片段之间和末尾存在仅含空白的间隙，禁止重叠及遗漏非空白字符），并映射所有实际可见文案目标——以 RFC 6901 JSON Pointer `path` 定位文稿可见文案，或以 `page` 与 `layers` 定位固定模板文字——标明 `"origin": "source"` 或 `"added"`（空槽 `""`、图片路径及仅控制装饰下划线的值不必映射）。对于原生图表（`chart`）和原生表格（`table`）的非空槽位，**不能**把整个字段 `path` 直接当单段字符串映射，而必须用 `path` 加 `data_path` 逐项定位解码后的 JSON 叶子字段（例如 `/categories/0`、`/series/0/name`、`/series/0/values/0`、`/unit`、`/headers/0`、`/rows/0/0`）。若 `original.txt` 中混入说明文字、角色标注或排版提示，未消费的非空白字符会触发片段校验失败或被列为 `omitted` 等待批准（想零差异免审批，`original.txt` 请只放实际入页正文）：
  ```json
  {
    "version": 1,
    "original_sha256": "<64位 sha256>",
    "fragments": [
      {"id": "title-1", "start": 0, "end": 2},
      {"id": "cat-1", "start": 3, "end": 8}
    ],
    "targets": [
      {"path": "/chapters/0/fields/title", "origin": "source", "fragments": ["title-1"]},
      {"path": "/chapters/0/fields/kicker", "origin": "added"},
      {"path": "/chapters/1/fields/data", "data_path": "/categories/0", "origin": "source", "fragments": ["cat-1"]},
      {"path": "/chapters/1/fields/data", "data_path": "/series/0/name", "origin": "added"},
      {"path": "/chapters/1/fields/data", "data_path": "/series/0/values/0", "origin": "added"},
      {"path": "/chapters/1/fields/data", "data_path": "/unit", "origin": "added"},
      {"path": "/chapters/2/fields/table", "data_path": "/headers/0", "origin": "added"},
      {"path": "/chapters/2/fields/table", "data_path": "/rows/0/0", "origin": "added"},
      {"page": "p01", "layers": ["brand", "footer"], "origin": "added"}
    ]
  }
  ```
- 比对仅对换行、空白与全半角字符做有限归一；原文遗漏（`omitted`）、未映射新增（`added`）、改写（`rewritten`）、模板遗留字（`template_text`）及渲染偏差（`rendered_mismatch`）均会被拦截。编辑器工具栏计数等非幻灯片 UI 不计入正文；当前不提供可配置的自动幻灯片页码图层，手动写入稿件槽位或固定模板图层的 `01`–`04`／`folio` 等页码均按普通可见文案核对（若原文已有该页码则按 `"source"` 映射，否则须标为 `"origin": "added"` 并取得有效用户批准，不因字段名或数字形式豁免）；幻灯片页脚同样计入。
- `"origin": "added"` 仅算披露。若文稿与原文零差异，无需批准文件即可通过；存在已披露的新增或模板字时，必须展示给用户并取得明确批准文件 `copy-approval.json`（批准按有效输入、内容与差异摘要核验：产生实质变更须重新批准；未实质改变、或改后恢复为原获批状态且绑定一致时，仍可重新匹配原批准）：
  ```json
  {
    "version": 1,
    "decision": "approved",
    "approved_by": "<实际批准用户>",
    "approved_at": "<带时区的 ISO 8601 时间>",
    "evidence": "<用户明确批准这些差异的消息或记录引用>",
    "inputs": {
      "original_sha256": "<sha256>",
      "manuscript_sha256": "<sha256>",
      "copy_map_sha256": "<sha256>",
      "edits_sha256": null
    },
    "diff_sha256": "<sha256>",
    "approved_change_ids": ["<获准差异 ID>"]
  }
  ```
- 刻意留空的槽位请传 `""`：HTML、编辑器、内容与版式审计及 PPTX 均会跳过该槽位，不生成空框。
- 独立运行 `check_manuscript_copy.py` 返回 `0`（`passed`）、`1`（`draft`：缺对照、未批准或批准失效）或 `2`（`rejected`：输入/哈希/指针错误或实际产物偏离）。在 `make_deck.py` 与 `serve_deck.py` 可传入 `--original`、`--copy-map` 及可选 `--approval`：零差异稿仍须通过原文与映射核对（无需批准文件），存在文案差异时须提供绑定本次输入与差异的有效 `copy-approval.json`。只有同时通过 `--verify-html` 与文案 `passed` 才可达到 `layout_checked`；缺对照、待批准或浏览器编辑造成有效输入、内容或差异实质变更而未重新批准时最高为 `draft`（未实质改变或恢复为原获批状态且绑定一致时，可重新匹配原批准）；导出后可带 `--edits` 跑 `check_manuscript_copy.py` 复验（若编辑来自带 `--inheritance-review` 的制作或编辑流程，请一并传入同一份 `--inheritance-review`）。烧录在位图中的文字及 Office 客户端自动版式效果仍需人工目视核对。

## 制作并编辑整套演示

直接在编辑页交付文件时，使用[本地编辑入口](#在编辑页直接导出)。以下命令适用于批量制作及单文件离线交付。

```bash
python ppt-design-system/scripts/design_replay.py design-pack/design-system.json replay-plan.json --out ./replay-out
python ppt-design-system/scripts/make_deck.py design-pack.zip manuscript.json \
  --assets ./content-assets --original original.txt --copy-map copy-map.json \
  --verify-html --out ./first-draft
python ppt-design-system/scripts/make_deck.py design-pack.zip manuscript.json \
  --assets ./content-assets --edits ./edits.json \
  --original original.txt --copy-map copy-map.json --verify-html --out ./edited-draft
```

可输入已校验的设计包目录或 ZIP。文稿沿用 Reuse 的语义结构。固定素材从包内读取，可换素材从 `--assets` 读取，已登记的随包照片可用 `pack:文件名` 填入可换图片槽。传入 `--source` 可再次核对原稿和固定素材。首次匹配缺口写入 `compile-report.json`，确认补足后重新执行。

`--verify-html` 使用 Node/Playwright/Chromium，可指定 `--node /path/to/node`。既有 `design_replay.py SYSTEM PLAN --out OUT` 与 `make_deck.py PACK MANUSCRIPT --original ORIGINAL --copy-map MAP --verify-html --out OUT` 默认都会复用浏览器审计阶段已执行的截图，写出 `<out>/previews/slide-01.png` 等单页图和两列 `<out>/previews/overview.png`，并将实际预览路径分别记录在 `receipt.json`（重放）与 `make-report.json` 的 `html_layout_verification`（Make）。`make_deck.py` 保留 `replay-audit.json`，仅当 `--verify-html` 通过且原文文案复验通过时才将 `make-report.json` 标为 `layout_checked`（零差异稿仍须用 `--original` 和 `--copy-map` 核对，无需批准文件；存在文案差异时须有绑定本次输入与差异的有效用户批准）；省略 `--verify-html`、缺对照或待批准时最高为 `draft`，失败时为 `rejected`。浏览器审计失败时退出码为 `2`，并保留已截图页、其总览图与诊断目录便于看图排错。制作完成后应直接目检 `previews/overview.png`；布局检查与预览落盘不能代替编辑器交互、视觉评审、原生导出复核或既有版式／视觉批准流程。

如果请求最初只有风格名或描述，Make 与 `serve_deck.py` 都传入 `--style-request original-request.txt --style-selection style-selection.json`。[参考前置检查](style-preflight.md)在制作前核对研究与选型证据，输出 `style-selection-report.json`。委托选型和使用生成背景都不豁免参考研究。已有具体参考或明确批准沿用时，保留原命令。

复用参考设计时，制作和本地编辑命令均传入 `--inheritance-review inherited-layout.json`，见[复验清单](page-composition.md#检查沿用的标题与强调图层)（重放带 `--inheritance-review` 的旧格式 `edits.json` 补丁时，另按上文传入来自独立原始记录的 `--legacy-review-sha256`）。

- `deck.html` 是可离线打开的演示和编辑入口。默认一页一屏，支持翻页及全屏。点击编辑，再点页面上的图层或从列表选择。拖动或用右下角控制点缩放，右侧可输入精确坐标、改槽位文字和替换图片。组件内文字可单独改，组件位置和大小按组处理。换图支持 6 MiB 以内的 PNG、JPEG 或 WebP。
- 修改可存于当前浏览器。另存 HTML 会携带修改并继续可编辑。导出修改会得到 `edits.json`，可导入同一份演示，或用上面的命令重新生成 PPTX 和静态预览。重建应使用原设计包与 `manuscript.json`（连同 `original.txt`、`copy-map.json` 及当前有效的 `copy-approval.json`）；源设计包和原始输入作为编辑基线。
- `storyboard.md` 供审阅页序、任务和布局，`replay.html` 用于静态排版复核。HTML 的溢出提示检查文字槽，成稿还需看遮挡、焦点和阅读顺序。
- PPTX 支持原生文字、形状、直线箭头、单段三次 Bézier 自由曲线、图片及组件分组。自由曲线可在 PowerPoint 中调整形状尺寸与描边，移动单个节点时线条留在原位。本分支试验支持[小型原生表格及带数据的条形图、折线图](composition-fit.md#原生数据图层)，现有行列的数据编辑与导出沿用同一命令。保真度和字体在目标 Office 验收，打开文件、局部编辑、保存并重开是单独的检查。

### 在编辑页直接导出

```bash
python ppt-design-system/scripts/serve_deck.py design-pack.zip manuscript.json \
  --assets ./content-assets --original original.txt --copy-map copy-map.json \
  --name 演示稿
```

`--original`、`--copy-map` 与 `--approval`（存在已披露文案差异时一并传入 `--approval copy-approval.json`）均为可选参数，可在编辑页导出时同步复验文案：缺对照、待批准或页面内编辑造成有效输入、内容或差异实质变更时，导出最高为 `draft` 直至本次有效批准（未实质改变、或改后恢复为原获批状态且绑定一致时，仍可重新匹配原批准；导出后可带 `--edits` 重跑 `check_manuscript_copy.py` 确认）。打开命令给出的本机链接即可开始编辑。右上角「导出」可下载当前稿的可编辑 PPTX 和 16:9 PDF，也可另存可离线编辑的 HTML。左右位置和宽高按画幅百分比填写。「撤销」可恢复最近一次拖动、缩放、文字编辑、换图、重置或导入。

导出以点击时的编辑状态为准。PPTX 复用原生制作路径，PDF 使用 Chromium 输出一张幻灯片一页。PDF 需按前文安装 Node.js、Playwright 与 Chromium，也可设置 `REPLAY_PLAYWRIGHT_PACKAGE`、`REPLAY_CHROMIUM`，并用 `--node` 指定 Node.js。编辑页在服务运行期间可用，默认地址为 `http://127.0.0.1:8769/`。另存的单文件 HTML 可离线编辑，直接导出 PPTX/PDF 使用本机编辑入口。

传入 `--inheritance-review` 后，PDF 导出会在打印状态下核对已登记的分行和底色，以及各页文字是否超出槽位。发现偏差时，编辑页会指出对应页面和图层，保留当前修改供调整。文字通过槽位检查仍需目检重叠与阅读顺序。
