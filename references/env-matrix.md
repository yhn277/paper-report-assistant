# 环境依赖与判定（env matrix）

> `scripts/env_check.py` 的判定规则都写在这里；两者不一致时，以本文件为准并改脚本。
> 检测分四层：L1 解释器 / L2 系统二进制 / L3 Python 包 / L4 依赖与资产。

---

## L1 · 解释器

| 项 | 要求 | 说明 |
|---|---|---|
| Python | **≥ 3.10**（建议 3.11–3.13） | `paper-analyzer` 脚本用 `pathlib` + f-string，3.10+ 即可；`slide-maker` 官方按 3.11+ 测 |

> ⚠️ **多解释器陷阱**：同一台机器常有 3.13.x 两份以上并存（本机就有 3.13.12 与 3.13.14 同目录）。检测**必须打印 `sys.executable`**，不能只报版本号 —— 否则"装的包"和"跑的包"可能不是同一个。

---

## L2 · 系统二进制

| 项 | 要求 | 谁需要 | 缺失后果 |
|---|---|---|---|
| `pdftotext` | poppler ≥ 23 | 取全文最快路径（`paper-analyzer` R1） | 退回 pymupdf 读文本，不阻塞 |
| `pdftoppm` | poppler ≥ 23 | 整页渲染（取图回退路径） | 回退取图只能走 pymupdf 渲染 |
| `pdfimages` | poppler ≥ 23 | 抽取 PDF 内嵌位图 | 位图抽取退回 pymupdf |
| LibreOffice `soffice` | 任意近期版本 | `slide-maker` 渲染目检（`render_deck.sh`） | **降级**：跳过渲染目检，交付说明标注"未做像素级目检" |
| Chrome / Edge | 任一（headless） | `slide-maker` 的 **SVG 光栅化**（图标） | 与 cairosvg 二选一；**两者都缺则图标必失败**（降级，不是阻塞） |
| `ffmpeg` / `ffprobe` | 可选 | 仅 `ingest.py frames`（视频取帧） | 本项目不需要 |

> ⚠️ **路径脆弱点**：poppler 常来自 miniconda（`*conda*/Library/bin/`）而非独立安装。用户升级/卸载 conda，整条"取全文 + 取图回退"链路会一起断。检测必须打印**实际路径**，并在报告里点明来源。
> ⚠️ **soffice 通常不在 PATH**：Windows 上实测 `which soffice` 无输出，只能走 `C:\Program Files\LibreOffice\program\soffice.com`。**总则里写死绝对路径，不要依赖 PATH。**

---

## L3 · Python 包

| 包 | 要求 | 谁需要 | 缺失后果 | 严重度 |
|---|---|---|---|---|
| `python-pptx` | ≥ 1.0.0 | slide-maker 核心 | PPT 完全跑不了 | **阻塞（PPT）** |
| `pymupdf` | ≥ 1.24.0 | extract_pdf / 取全文 / 抽图 | 取图与 PDF 解析全废 | **阻塞（PPT）** |
| `Pillow` | ≥ 10.0.0 | 图像裁切、证据清单探测 | 取图废 | **阻塞（PPT）** |
| `matplotlib` | ≥ 3.8.0 | 原生图表 | 图表降级为静态图 | 降级 |
| `numpy` | ≥ 1.24.0 | `designed_charts` 直接 import | 分布图 / 雷达图废 | 降级 |
| `PyYAML` | 任意 | 读 `paths.yaml` | 退回内置解析器（见 `resolve_paths.py`），不致命 | 降级 |
| `markdown` | 任意 | `paper-analyzer/scripts/generate_html.py`（可选 import） | 降级为手拼 HTML | 降级 |
| `openpyxl` | ≥ 3.1（可选） | `ingest.py sheet` | 只在吃 .xlsx 时需要 | 降级 |
| `python-docx` | ≥ 1.0（可选） | `ingest.py doctext` | 论文入口是 PDF 时非阻塞 | 降级 |
| `cairosvg` | ≥ 2.7（可选） | SVG 光栅化备选 | 与 Chrome/Edge 二选一 | 降级 |

> **禁止项**：`slide-maker` 的 `requirements.txt` 之外**不要装包**。实测 `pip install -r` 曾整体失败（`skia-pathops` / `uharfbuzz` / `edge-tts` 对 py3.13-win 无轮子）—— 那三个属于**另一个** PPT skill，与本项目无关。
> `pymupdf` 的 import 名兼容 `pymupdf` 与旧 `fitz`，两种都要试；新版会因 `fitz` 弃用而报警告，检测时应静默。

---

## L4 · 依赖与资产

| 项 | 要求 | 缺失后果 |
|---|---|---|
| 4 个子 skill | 由 `paths.yaml` 解析（env → 探测 → 兜底） | **阻塞**：对应分支不能跑，不许"自己写一份"顶替 |
| 编辑部杂志 3 件套 | 随本 skill 分发（`templates/`） | **阻塞**：写作汇总分支没有呈现层 |
| slide-maker 模板注册表 | 目录可写即可 | 空表合法（走"设计一套干净的"分支），但会多一次方向门禁 → **提示词里直接指定风格跳过** |
| `taste.md` 用户口味档 | 可选 | 缺失静默跳过 |

---

## 判定规则（写死，不许即兴）

| 条件 | 判定 | 动作 |
|---|---|---|
| `python-pptx` / `pymupdf` / `Pillow` 任一缺失 | **阻塞（PPT）** | PPT 分支直接报错退出，**不降级硬上** |
| `pdftotext` 与 `pymupdf` 同时不可用 | **阻塞（写作汇总）** | 无法读 PDF 全文，要用户提供文本版 |
| 子 skill 或模板 3 件套缺失 | **阻塞** | 按 `paths.yaml` 提示放同级目录或设环境变量 |
| `matplotlib` / `numpy` 缺失 | 降级 | 图表改静态图，交付说明写明 |
| Chrome/Edge 与 cairosvg 同时缺失 | 降级 | 不用图标；**不许用 emoji 顶替** |
| LibreOffice 缺失 | 降级 | 跳过渲染目检，标注"未做像素级目检" |
| 任何缺失 | — | **不许静默通过**：必须写进交付说明的「环境」一节 |

退出码：`0` 完备 / `1` 仅降级 / `2` 存在阻塞。

---

## 一条命令拿全部实况

```bash
# 完整检测（人读）
python <skill>/scripts/env_check.py
# 只看某条分支的判定
python <skill>/scripts/env_check.py --branch ppt
# 机器读（供上层调度）
python <skill>/scripts/env_check.py --json
# 路径解析单独看
python <skill>/scripts/resolve_paths.py
# slide-maker 自己的自检（覆盖保存位置、模板注册表等它关心的项）
python <slide-maker>/scripts/check_env.py
```

## 缺失时的修复命令

```bash
# poppler（取全文 + 取图回退）—— 三选一
conda install -y -c conda-forge poppler
brew install poppler
sudo apt-get update && sudo apt-get install -y poppler-utils

# Python 包（只装缺的）
python -m pip install python-pptx pymupdf Pillow matplotlib numpy PyYAML markdown openpyxl

# 可选：python-docx（吃 .docx 时才需要）
python -m pip install python-docx

# 可选：cairosvg（无 Chrome/Edge 时的图标备选；Windows 常因缺 libcairo 失败）
python -m pip install cairosvg

# LibreOffice / Chrome
winget install --id TheDocumentFoundation.LibreOffice
winget install --id Google.Chrome
```

`scripts/install_deps.sh` / `scripts/install_deps.ps1` 会自动做上面这些：只装缺的、打印系统依赖指引、装完复检。

---

## 逐 skill 依赖矩阵

| skill | 联网 | GPU | 装包 | 系统二进制 | 交互闸门 | 无头可跑 |
|---|---|---|---|---|---|---|
| `academic-writing-skills` | 否 | 否 | 否 | 无 | **有**（Pre-Draft Blueprint 等确认） | ⚠️ 只调审计脚本，绕开 drafting |
| `nature-paper-xray` | 否 | 否 | 否 | 无 | 无 | ✅ **天然无头** |
| `paper-analyzer` | ⚠️ R2 搜 GitHub；原模板要 CDN | 否 | 否 | PDF 读取 | **有**（R4 问风格） | ⚠️ 预置风格 + 关 R2 + 换模板 |
| `slide-maker` | 否（素材自足时） | 否 | 否 | LibreOffice + Chrome/Edge | **有**（5 个 🔴 CHECKPOINT） | ⚠️ 预置访谈 + 逐点豁免 |

> 结论：只有 `nature-paper-xray` 开箱即用无头，其余三个都要"预置 + 绕闸门"—— 这正是本 skill 的主要工作量。
