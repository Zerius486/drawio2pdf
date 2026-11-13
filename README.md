# Draw.io 高保真数学矢量 PDF 渲染器 (drawio-pdf-renderer)

基于 Linux 现代化排版栈（`PangoCairo` + `DejaVu Serif` 数学衬线体 + `Noto Sans CJK SC`）构建的独立工程工具，使用 **`uv`** 进行环境与项目管理，专门用于将带有 LaTeX 数学公式和中文说明的 Draw.io (`.drawio` / `.xml`) 图纸直接渲染导出为出版级、纯矢量的 PDF 文档。

输出为真实矢量（文字、线条、箭头均为 PDF 路径与字形，而非位图），可无损缩放、可搜索选中文本。

---

## 核心特性

1. **`uv` 现代工程与环境隔离**
   - 使用 `uv venv --system-site-packages` 创建项目隔离的 `.venv`，生成 `uv.lock` 锁文件，安全桥接底层系统 `pycairo` 与 `PyGObject (PangoCairo)` C 绑定，零污染主机全局 Python 环境。
2. **正规数学公式排版（`DejaVu Serif` + `Pango` OpenType GPOS）**
   - 自动将 `\( ... \)` 与 `$$ ... $$` 中的 LaTeX 语法编译为真实数学排版效果，公式内部自动切换为 `DejaVu Serif` 数学衬线字体，彻底解决 CJK 字体下希腊字母全角与组合音标错位问题。
   - **组合重音符号**：\(\hat{\theta}, \hat{\omega}(k), \bar{\omega}, \dot{x}\) 通过 OpenType GPOS 锚点精确居中于字母正上方。
   - **真实上下角标与算子**：\(R_{k+1}, R_k^{-1}, \omega_n^2, \eta_{\text{fit}}, \mathcal{L}, \int_{t_1}^{t_2}, \sum_{k=1}^{N_s}\)。
3. **思源黑体（`Noto Sans CJK SC`）中文分级排版**
   - 中文说明采用 `Noto Sans CJK SC`，数学公式采用 `DejaVu Serif`，兼顾中文可读性与学术论文级公式美观度。
4. **平面零交叉与通道居中标签布局（Planar Zero-Crossing Checker）**
   - 内置计算几何算法检测折线相交，并将跨泳道 Z 型连线的标签胶囊居中对齐于通道走廊中心，杜绝标签遮挡节点卡片。
5. **完整的 Draw.io 语义还原**
   - 支持泳道（swimlane）、圆角矩形、菱形、椭圆、虚线、双向/单向箭头、多行文本与 HTML 标签文本。

---

## 环境要求

- **Linux**（依赖 GTK / PangoCairo 系统库，暂不支持 Windows / macOS）
- **Python ≥ 3.10**
- **[`uv`](https://docs.astral.sh/uv/)**（用于创建与同步虚拟环境）
- 系统库与字体（Debian / Ubuntu 示例）：

```bash
sudo apt update
sudo apt install -y python3-gi python3-cairo gir1.2-pango-1.0 \
                    fonts-noto-cjk fonts-dejavu
```

> `pycairo` 与 `PyGObject` 通过 `--system-site-packages` 从系统 Python 环境继承，因此**不需要**也无法通过 pip/uv 常规安装，必须先装好上面的系统包。

---

## 安装

```bash
# 1. 克隆仓库
git clone https://github.com/Zerius486/drawio-pdf-renderer.git
cd drawio-pdf-renderer

# 2. 创建带系统 C 绑定桥接的虚拟环境（关键：--system-site-packages）
uv venv --system-site-packages

# 3. 生成本地锁文件（运行时依赖为空，C 绑定来自系统）
uv lock

# 4. 构建并安装本项目到 .venv，生成 `drawio2pdf` 命令（首次约十余秒）
uv sync
```

验证环境可用：

```bash
uv run python -c "import cairo, gi; gi.require_version('PangoCairo','1.0'); \
from gi.repository import PangoCairo; print('PangoCairo OK')"
```

---

## 快速使用

以下命令均在本仓库根目录执行。推荐用 `uv run drawio2pdf ...`（`uv sync` 之后可用，自动使用项目 `.venv`）；也可用包装脚本 `./bin/drawio2pdf`（自带仓库定位与 `.venv` 补建，可在任意目录调用，无需先 `uv sync`）。

### 1. 单个图纸转换为矢量 PDF

```bash
uv run drawio2pdf convert input.drawio -o output.pdf
# 或
./bin/drawio2pdf convert input.drawio -o output.pdf
```

不传 `-o` 时，输出与输入同名的 `.pdf`。可通过 `--font` 指定主字体（默认 `Noto Sans CJK SC`）。

### 2. 批量转换目录下所有图纸并做零交叉校验

```bash
uv run drawio2pdf batch ./docs --check
# 或
./bin/drawio2pdf batch ./docs --check
```

### 3. 单独检测图纸是否存在连线交叉

```bash
uv run drawio2pdf check input.drawio
```

### 4. 一键生成、零交叉检验并渲染 Skywalker 核心设计图

```bash
uv run drawio2pdf skywalker ./docs
```

`skywalker` 子命令会在目标目录下生成两张内置核心设计图的 `.drawio` 文件，逐一校验平面性并输出同名 `.pdf`；任一图纸存在交叉时以非零状态码退出。

> 若不在仓库根目录，可用 `uv run --directory /path/to/drawio-pdf-renderer drawio2pdf ...`，或直接用 `/path/to/drawio-pdf-renderer/bin/drawio2pdf`。未执行 `uv sync` 时也可用 `uv run python -m drawio_renderer ...`。

---

## 图纸书写约定

- 输入为 Draw.io 的 **未压缩 XML**（`.drawio` 中 `<mxGraphModel>` 直接可读，而非 base64 + deflate 压缩内容）。
- 数学公式写在同一行文本内，使用 `\( ... \)`（行内）或 `$$ ... $$`（独立公式）。
- 文本可使用 `<b>` / `<i>` / `<br>` 等简单 HTML 标签，渲染时转换为 Pango 标记。
- 页面尺寸取自 `mxGraphModel` 的 `pageWidth` / `pageHeight`，建议按内容调整以免裁切。

---

## 项目结构

```text
drawio-pdf-renderer/
├── bin/drawio2pdf              # 可执行包装脚本（自动定位仓库与 .venv）
├── drawio_renderer/
│   ├── cli.py                  # 子命令：convert / check / batch / skywalker
│   ├── core.py                 # .drawio XML 解析（泳道、节点、连线、样式）
│   ├── renderer.py             # PangoCairo 矢量绘制与 PDF 输出
│   ├── math_pango.py           # LaTeX 子集 → Pango OpenType 标记
│   ├── crossing_checker.py     # 折线相交（平面性）检测
│   └── skywalker_diagrams.py   # 内置 Skywalker 设计图生成器
├── pyproject.toml              # 项目元数据（含 drawio2pdf 入口点）
├── uv.lock                     # uv 锁文件
├── requirements.txt            # 系统绑定版本说明
└── LICENSE                     # MIT
```

---

## 常见问题

- **`uv run drawio2pdf` 提示 command not found**：还没 `uv sync`（本项目未安装），执行一次即可，或改用 `./bin/drawio2pdf`。
- **`ModuleNotFoundError: No module named 'gi'` / `cairo`**：系统未安装 `python3-gi`、`python3-cairo`，或 `.venv` 不是用 `--system-site-packages` 创建的。删除 `.venv` 后按上文重建。
- **中文显示为方块**：未安装 `fonts-noto-cjk`。
- **公式回退为普通文本**：检查 `\(` / `\)` 定界符与反斜杠是否被 XML 转义。
- **PDF 内容被裁切**：调整 `mxGraphModel` 的 `pageWidth` / `pageHeight`。

---

## 许可

本项目采用 [MIT License](LICENSE)。
