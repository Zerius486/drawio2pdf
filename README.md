# Draw.io 高保真数学矢量 PDF 渲染器 (drawio-pdf-renderer)

基于 Linux 现代化排版栈（`PangoCairo` + `DejaVu Serif` 数学衬线体 + `Noto Sans CJK SC`）构建的独立工程工具，使用 **`uv`** 进行环境与项目管理，专门用于将带有 LaTeX 数学公式和中文说明的 Draw.io (`.drawio` / `.xml`) 图纸直接渲染导出为出版级、纯矢量的 PDF 文档。

---

## 核心特性

1. **`uv` 现代工程与环境隔离**：
   - 使用 `uv venv --system-site-packages` 创建项目隔离的 `.venv` 虚拟环境，生成 `uv.lock` 锁文件，安全桥接底层系统 `pycairo` 与 `PyGObject (PangoCairo)` C 绑定，零污染主机全局 Python 环境。
2. **正规数学公式排版（`DejaVu Serif` + `Pango` OpenType GPOS）**：
   - 自动将 `\( ... \)` 与 `$$ ... $$` 中的 LaTeX 语法编译为真实数学排版效果，公式内部自动切换为 `DejaVu Serif` 数学衬线字体（彻底解决 CJK 字体下希腊字母全角与组合音标错位问题）。
   - **组合重音符号**：\(\hat{\theta}, \hat{\omega}(k), \bar{\omega}, \dot{x}\) 通过 OpenType GPOS 锚点精确居中于字母正上方。
   - **真实上下角标与算子**：\(R_{k+1}, R_k^{-1}, \omega_n^2, \eta_{\text{fit}}, \mathcal{L}, \int_{t_1}^{t_2}, \sum_{k=1}^{N_s}\)。
3. **思源黑体（Noto Sans CJK SC）中文分级排版**：
   - 中文说明采用 `Noto Sans CJK SC`，数学公式采用 `DejaVu Serif`，兼顾中文可读性与学术论文级公式美观度。
4. **平面零交叉与通道居中标签布局（Planar Zero-Crossing Checker）**：
   - 内置计算几何算法检测折线相交，并自动将跨泳道 Z 型连线的标签胶囊居中对齐于通道走廊中心，杜绝标签遮挡节点卡片。

---

## 环境初始化与 `uv` 管理

```bash
cd /home/zerius/Projects/drawio_pdf_renderer

# 1. 使用 uv 创建带系统 C 绑定桥接的虚拟环境
uv venv --system-site-packages

# 2. 生成/更新 uv.lock 锁文件
uv lock
```

---

## 快速使用

可通过 `uv run` 或包装脚本 `bin/drawio2pdf` 直接运行：

### 1. 一键生成、零交叉检验并渲染 Skywalker 核心设计图
```bash
uv run --directory /home/zerius/Projects/drawio_pdf_renderer python -m drawio_renderer skywalker /home/zerius/Projects/h7_framework/docs
# 或使用可执行脚本：
/home/zerius/Projects/drawio_pdf_renderer/bin/drawio2pdf skywalker /home/zerius/Projects/h7_framework/docs
```

### 2. 单个图纸转换导出为 PDF
```bash
/home/zerius/Projects/drawio_pdf_renderer/bin/drawio2pdf convert input.drawio -o output.pdf
```

### 3. 批量转换目录下所有图纸并进行零交叉校验
```bash
/home/zerius/Projects/drawio_pdf_renderer/bin/drawio2pdf batch /home/zerius/Projects/h7_framework/docs --check
```

### 4. 单独检测图纸是否存在箭头交叉
```bash
/home/zerius/Projects/drawio_pdf_renderer/bin/drawio2pdf check input.drawio
```
