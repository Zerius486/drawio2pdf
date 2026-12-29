# `drawio2pdf` 工程规范

## 目录分工
- `drawio_renderer/`：基于 `PangoCairo` + `Typst`（可选矢量公式后端）的通用 Draw.io 矢量 PDF 渲染核心：
  - `cli.py`：命令行接口（`convert` / `check` / `batch` / `fonts`，无业务耦合）
  - `fonts.py`：内置排版字体预设与零 GUI fontconfig 探测/回退
  - `core.py`：`.drawio` XML 解析（压缩/未压缩、多页、`<object>`/`<UserObject>`、父子相对坐标、`edgeLabel`）
  - `routing.py`：渲染与检测共用的边路由、形状边界求交、贝塞尔曲线与标签锚点计算
  - `math_ast.py`：递归下降 LaTeX AST 解析及 Pango/Typst 双目标代码生成
  - `math_pango.py`：富文本换行拆分、定界符分段与安全 Pango Markup 转换
  - `math_typst.py`：基于 `typst` + `librsvg (Rsvg)` 的批量缓存矢量公式编译与基线测量
  - `renderer.py`：分层纯矢量 PDF 绘制（泳道、节点形状、连线箭头、Typst/Pango 混排、调试叠加）
  - `crossing_checker.py`：边交叉、共线重叠、边穿节点、标签遮挡与画布越界检测（不依赖 GUI 库）
  - `builder.py`：通用编程式 `.drawio` XML 构建器（`DrawioBuilder`）
- `examples/`：独立示例脚本（如 `skywalker_diagrams.py`）
- `tests/`：`pytest` 单元与端到端 PDF 矢量回归测试
- `bin/drawio2pdf`：命令行入口包装脚本

## 核心约束
- **纯矢量与公式排版**：保持输出为可搜索/可无损缩放的真实矢量 PDF（`pdfimages -list` 必须为空，禁止栅格化回退）；`typst` 后端须经 `Rsvg.Handle.render_document` 直接写入 Cairo 矢量路径，Pango 回退须保持数学斜体与 OpenType GPOS 组合音标定位。
- **环境桥接**：依赖系统级 `pycairo`、`PyGObject (PangoCairo)` 与 `gir1.2-rsvg-2.0` C 绑定，使用 `uv venv --python /usr/bin/python3 --system-site-packages` 隔离管理（`.venv` 不入 Git）。
- **无耦合 CLI**：`check`（不带 `--debug-pdf` 时）与 `fonts` 子命令严禁导入 `cairo` / `gi` / `typst`。

## 验证与提交
- 修改代码后运行：`uv run --no-sync ruff check . && uv run --no-sync mypy drawio_renderer && uv run --no-sync pytest -v`。
- 提交信息遵循中文 Conventional Commits。
