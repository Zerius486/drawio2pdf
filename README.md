# Draw.io 高保真数学矢量 PDF 渲染器 (drawio2pdf)

基于 Linux 现代化矢量排版栈（`PangoCairo` + `Typst` 数学引擎 + `librsvg` + `Noto Sans CJK SC`）构建的通用 Draw.io 渲染工具，使用 **`uv`** 进行环境与项目管理，将 `.drawio` / `.xml` 图纸直接导出为出版级、纯矢量的 PDF 文档。

输出为真实矢量（文字、线条、箭头及 Typst 公式均为 PDF 路径与矢量字形，`pdfimages -list` 为空），可无损缩放、正文可搜索选中。

---

## 核心特性

1. **双后端纯矢量数学排版（Typst + Pango AST）**
   - 自研递归下降 LaTeX AST 解析器（[math_ast.py](drawio_renderer/math_ast.py)），支持嵌套花括号、上下标、分式、根号、二项式 `\binom`、`\overset`/`\underset`、矩阵（`bmatrix`/`pmatrix`/`cases`）、重音符号、`\mathbf`/`\bm`/`\mathcal`/`\mathbb`、常用关系/逻辑符号（`\triangleq`/`\coloneqq`/`\ell`/`\top`/`\implies`/`\iff`）及不等号 `<`/`>` 安全转义；Typst 后端自动将配对 `\|...\|` 紧凑编译为 `norm(...)`。
   - **默认 `auto` 模式（推荐）**：优先使用 `typst` + `librsvg` 批量编译数学公式为纯矢量 SVG，内置 PangoCairo/Typst `96/72` DPI 换算、块级公式 `1.10×` 增强、按预设可调 `--math-scale` 光学字号（默认随预设 `1.02`–`1.08`）与 `Pango.attr_shape_new`，实现中文与 Typst 公式同行无缝混排、自动折行、局部加粗/着色保真与块级 `$$...$$` 自动居中。支持 `\odot`/`\otimes`/`\oplus`/`\ominus`/`\oslash` 与含顶层逗号的块级公式。
   - **`pango` 模式**：零 Typst 依赖的轻量化排版路径，公式内部使用衬线数学字体（如 `DejaVu Serif`）与 OpenType GPOS 组合重音定位。
   - 支持 `\( ... \)`、`$$ ... $$`，可选开启 `--inline-dollar`（内置护栏避免误伤 `$TUNE / $SYSID` 与 `$5` 等文本）。
2. **多通道字体预设与富文本排版**
   - 内置 6 套跨中英文/公式/代码字体预设（`--font-preset`）：`modern`、`academic`、`ieee`、`serif`、`handwriting`、`mono`，自动通过 `fontconfig` 检测本机字体并构建安全回退链；运行 `drawio2pdf fonts` 可查看预设解析结果与本机推荐字体。
   - 支持四通道字体覆盖（`--font`、`--heading-font`、`--code-font`、`--math-font`，其中 `--math-font` 支持逗号分隔回退链），以及节点级 `fontFamily` 样式（含 `DrawioBuilder` 参数 `font_family` / `font_style`）。
   - 支持 `--font-scale {auto,<float>}` 页面级统一自适应字号缩放（默认 `auto`：留白充裕的图自动等比放大至 `1.38×`，密集图维持接近 `1.0×` 防溢出），兼顾卡片饱满度与全局一致性。
   - 支持 `<font face="..." size="..." color="...">`、`<code>`/`<tt>` 等宽徽章、`<mark>` 高亮、`<s>`/`<del>`/`<strike>` 与 `fontStyle` 位 `8` 删除线、CSS `font-family`/`font-size`/`letter-spacing`/`text-decoration: line-through`，以及 `--line-spacing` 多行行距倍率。
3. **出版级视觉还原与通用 Draw.io 兼容**
   - 支持输出纯矢量 **PDF** 与 **SVG**（`-o out.svg` / `batch --format svg`）；支持**透明背景**（`--transparent`）、`paper`、`white`、自定义 `#RRGGBB` 及自动读取 `<mxGraphModel background="...">`。
   - 支持**压缩**（`base64 + raw deflate + URL-encoded`）与**未压缩** `.drawio` 文件，支持**多页** `<mxfile>` 与独立 `<mxGraphModel>`。
   - 支持 `<object>` / `<UserObject>` 包装节点、递归 `parent` 相对坐标展开（泳道/透明 `group` 嵌套）、独立 `edgeLabel` 子标签与自由端点边（`sourcePoint` / `targetPoint`）。
   - 支持水平与垂直泳道（`horizontal=0`）、圆角/直角矩形（遵循完整 `arcSize`，含胶囊 `arcSize=50`）、菱形（`rhombus`）、椭圆（`ellipse`）、圆柱（`cylinder`/`cylinder3`）、平行四边形（`parallelogram`）、六边形（`hexagon`）、梯形（`trapezoid`）、三角形（`triangle`）、波浪文档（`document`）、双线子流程（`process`）、折角便签（`note`）、云朵（`cloud`）与多行自由文本。
   - 支持纯矢量四向线性渐变（`gradientColor` / `gradientDirection`）、多层柔和矢量阴影、`fontSize`、`fontColor`、`<font color>` / `<span style="color:...">` 局部着色、项目符号悬挂缩进、文本防溢出自动微缩、`spacing*`、`opacity`/`fillOpacity`/`strokeOpacity`、`rotation`、正交圆角拐弯（`rounded=1`）、三次贝塞尔曲线（`curved=1`）、箭头端点精准回缩与交叉跳线拱桥/留白（`jumpStyle=arc|gap`）。
   - 支持 `--crop` 与 `--margin` 自动按内容包围盒裁剪画布，以及 `--pages` 多页筛选。
4. **升级版平面性与布局质量门禁（`check`）**
   - 不依赖 Cairo/GTK/Typst 即可高速运行，检测 5 类问题：边交叉/T 型交叉（`edge_crossing`）、共线重叠（`edge_overlap`）、边穿节点（`edge_node_collision`）、标签遮挡（`label_overlap`）与画布越界（`canvas_overflow`）。
   - 支持 `--format json` 供 CI/自动化解析，以及 `--debug-pdf` 输出红色高亮诊断图。
5. **编程式绘图构建器（`DrawioBuilder`）**
   - 提供公开 API `from drawio_renderer import DrawioBuilder`，快速生成规范的多页 `.drawio` 图纸（示例见 [examples/skywalker_diagrams.py](examples/skywalker_diagrams.py)）。

---

## 环境要求

- **Linux**（依赖 GTK / PangoCairo / librsvg2 系统库）
- **Python ≥ 3.10**
- **[`uv`](https://docs.astral.sh/uv/)**
- 系统库、字体与校验工具（Debian / Ubuntu 示例）：

```bash
sudo apt update
sudo apt install -y python3-gi python3-gi-cairo python3-cairo gir1.2-pango-1.0 gir1.2-rsvg-2.0 \
                    fonts-noto-cjk fonts-dejavu poppler-utils
```

> `pycairo`、`PyGObject`、`PangoCairo`、`Rsvg` 通过 `--python /usr/bin/python3 --system-site-packages` 从系统 Python 继承；`typst` 与开发工具（`pytest`、`ruff`、`mypy`）由 `uv sync` 自动安装到 `.venv`。

---

## 安装

```bash
git clone https://github.com/Zerius486/drawio2pdf.git
cd drawio2pdf

# 绑定系统 Python 以继承 C 绑定（关键：--python /usr/bin/python3 --system-site-packages）
uv venv --python /usr/bin/python3 --system-site-packages

# 安装运行依赖（typst）与开发工具（pytest / ruff / mypy）
uv sync --dev --python /usr/bin/python3

# 独立生产安装到全局 PATH（隔离在 pipx venv，脱离开发目录，支持 pipx upgrade drawio2pdf）
pipx install --system-site-packages --python /usr/bin/python3 \
    git+https://github.com/Zerius486/drawio2pdf.git
```

---

## 快速使用

### 1. 转换单个图纸（`convert`）

```bash
uv run --no-sync drawio2pdf convert input.drawio -o output.pdf

# 裁剪画布并指定数学后端 / 多页范围 / 调试叠加
uv run --no-sync drawio2pdf convert input.drawio -o output.pdf \
    --math-backend typst --crop --margin 16 --pages 1,3-4 --debug-overlay
```

常用参数：`--font-preset {modern,academic,ieee,serif,handwriting,mono}`、`--font`、`--heading-font`、`--code-font`、`--math-font`、`--math-backend {auto,typst,pango}`、`--math-scale`、`--font-scale {auto,<float>}`、`--line-spacing`、`--background`、`--transparent`、`--jump-style {none,arc,gap}`、`--pages`、`--crop`、`--margin`、`--inline-dollar`、`--strict`、`--debug-overlay`、`-q`。输出路径以 `.svg` 结尾时自动导出纯矢量 SVG。

| 预设 | 风格定位 | 主体 / 标题字体链 | Typst 数学字体 | 默认 `math_scale` |
| :--- | :--- | :--- | :--- | :--- |
| `modern` | 现代无衬线（默认） | `Ubuntu Sans, Noto Sans CJK SC, DejaVu Sans` | 内置 New Computer Modern Math | `1.08` |
| `academic` | 学术论文衬线 | `Libertinus Serif, Noto Serif CJK SC, DejaVu Serif` | `Libertinus Math` | `1.05` |
| `ieee` | IEEE / Times 紧凑衬线 | `TeX Gyre Termes, Noto Serif CJK SC, DejaVu Serif` | `TeX Gyre Termes Math` | `1.04` |
| `serif` | 出版混排衬线 | `STIX Two Text, LXGW Neo ZhiSong, Noto Serif CJK SC` / 标题无衬线 | `STIX Two Math` | `1.05` |
| `handwriting` | 手绘 / 教学笔记 | `LXGW WenKai, Noto Sans CJK SC, DejaVu Sans` | `Libertinus Math` | `1.04` |
| `mono` | 技术协议等宽 | `JetBrains Mono, Noto Sans Mono CJK SC, DejaVu Sans Mono` | `DejaVu Math TeX Gyre` | `1.02` |

### 2. 查看内置字体预设与本机字体探测（`fonts`）

```bash
drawio2pdf fonts
```

不依赖 Cairo/GTK/Typst，直接报告 6 套预设在当前系统解析后的实际字体链及推荐的 CJK / 等宽 / 数学字体。

### 3. 几何与布局检查（`check`）

```bash
uv run --no-sync drawio2pdf check input.drawio
uv run --no-sync drawio2pdf check input.drawio --format json
uv run --no-sync drawio2pdf check input.drawio --debug-pdf debug.pdf
```

可按需禁用子检查：`--no-node-check`、`--no-label-check`、`--no-overflow-check`。

### 4. 批量转换与校验（`batch`）

```bash
uv run --no-sync drawio2pdf batch ./docs -r -o ./out --check -j 4
```

任一文件渲染失败或布局校验不通过时，`batch --check` 会以非零状态码退出。

### 5. 示例脚本（`skywalker` 已从主 CLI 移除并解耦）

```bash
uv run --no-sync python examples/skywalker_diagrams.py ./out_examples --render
```

---

## 项目结构

```text
drawio2pdf/
├── bin/drawio2pdf              # 可执行包装脚本
├── drawio_renderer/
│   ├── cli.py                  # 子命令：convert / check / batch / fonts
│   ├── fonts.py                # 字体预设与零 GUI fontconfig 探测/回退
│   ├── core.py                 # .drawio XML 解析（压缩、多页、嵌套坐标、edgeLabel）
│   ├── routing.py              # 共享边路由、形状边界求交、贝塞尔曲线与标签锚点
│   ├── math_ast.py             # 递归下降 LaTeX AST + Pango/Typst 代码生成
│   ├── math_pango.py           # 富文本拆分、定界符分段与安全 Pango Markup
│   ├── math_typst.py           # Typst + Rsvg 批量缓存矢量公式后端
│   ├── renderer.py             # 分层纯矢量 PDF 输出与 Typst/Pango 混排
│   ├── crossing_checker.py     # 交叉 / 重叠 / 碰撞 / 越界检测
│   └── builder.py              # 公开编程式 DrawioBuilder
├── examples/
│   └── skywalker_diagrams.py   # 独立示例生成器
├── tests/                      # pytest 单元与端到端 PDF 矢量回归测试
├── .github/workflows/ci.yml    # GitHub Actions CI（ruff / mypy / pytest）
├── pyproject.toml              # 项目元数据与工具配置
├── uv.lock                     # uv 锁文件
└── LICENSE                     # MITNC-1.1
```

---

## 开发校验

```bash
uv run --no-sync ruff check .
uv run --no-sync mypy drawio_renderer
uv run --no-sync pytest -v
```

---

## 许可

本项目采用 [MITNC-1.1（MIT + No Capture）](LICENSE) 许可协议（`LicenseRef-MITNC-1.1`）。
