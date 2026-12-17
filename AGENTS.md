# `drawio2pdf` 工程规范

## 目录分工
- `drawio_renderer/`：基于 `PangoCairo` + `DejaVu Serif` + `Noto Sans CJK SC` 的 Draw.io 矢量 PDF 渲染核心（`cli.py`、`core.py`、`math_pango.py`、`renderer.py`、`crossing_checker.py`、`skywalker_diagrams.py`）。
- `bin/drawio2pdf`：命令行入口脚本。

## 核心约束
- **纯矢量与公式排版**：保持输出为可搜索/可无损缩放的真实矢量 PDF（禁止栅格化回退）；公式渲染须保持数学斜体与 OpenType GPOS 组合音标定位，避免被 CJK 字体抢占字形。
- **环境桥接**：依赖系统级 `pycairo` 与 `PyGObject (PangoCairo)` C 绑定，使用 `uv` 隔离管理（`.venv` 不入 Git）。

## 验证与提交
- 修改渲染逻辑后，使用示例 `.drawio` 图纸运行 `./bin/drawio2pdf` 验证输出矢量 PDF 与几何交叉检测无异常。
- 提交信息遵循中文 Conventional Commits。
