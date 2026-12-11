# paper-report-assistant · 论文总结汇报助手

> 一个入口，两条管线：**能读的报告**（HTML）与 **能讲的 PPT**（.pptx）。
> 用户只说一句"帮我总结这篇论文"或"做个组会 PPT"，入口自动判断走哪条，再调度下面的子 skill。

---

## 前置依赖

本 skill **不内置**论文解读与 PPT 生成的实现，它调度 4 个现有 skill。运行前必须让它们可取到（放同级目录即可，路径自动探测；见 §配置）。

### 1) 依赖的 skill（缺一，对应分支不能跑）

| skill | 在本项目里的角色 | 必需判据（目录里必须有） |
|---|---|---|
| `academic-writing-skills` | 质检层：claim scope 分层、禁用词表、套话审计 | `references/banned_words.md`、`scripts/audit_prose_patterns.py` |
| `nature-paper-xray` | 理解层：作者路径重建、承重判断、证据边界 | `references/deep-reading-protocol.md` |
| `paper-analyzer` | 结构层：九段路标、参数颗粒度 | `scripts/generate_html.py` |
| `slide-maker` | PPT 唯一实现：访谈→计划→构建→lint→critic | `scripts/extract_pdf.py`、`scripts/plan_wordcount.py`、`scripts/check_env.py` |

> ⚠️ `academic-writing-skills` 的**残缺副本**很常见（某些 skill 的 `_deps/` 下只有 `paper-review` 子 skill）。
> 本 skill 用上面的判据自动识别完整版，认不出就报"未找到"，不会拿残缺副本硬跑。

### 2) Python

- **Python ≥ 3.10**（建议 3.11–3.13）
- 包：`python-pptx>=1.0.0`、`pymupdf>=1.24.0`、`Pillow>=10.0.0`、`matplotlib>=3.8.0`、`numpy>=1.24.0`、`PyYAML`、`markdown`、`openpyxl>=3.1`
- 可选：`python-docx`（吃 .docx 时）、`cairosvg`（无 Chrome/Edge 时的图标光栅化备选）
- **不要装** `skia-pathops` / `uharfbuzz` / `edge-tts` —— 那是别的 PPT skill 的依赖，本链路用不到，而且在 py3.13 + Windows 上没有轮子。

### 3) 系统二进制

| 项 | 用途 | 缺失后果 |
|---|---|---|
| poppler（`pdftotext` / `pdftoppm` / `pdfimages`） | 取全文、整页渲染、抽位图 | 退回 pymupdf，不阻塞 |
| LibreOffice（`soffice`） | PPT 渲染目检 | **降级**：跳过目检并在交付说明标注 |
| Chrome / Edge | PPT 图标光栅化 | 与 cairosvg 二选一；都缺则图标失败（降级） |

### 4) 一次装齐

```bash
python scripts/env_check.py          # 先看缺什么（0 完备 / 1 降级 / 2 阻塞）
bash scripts/install_deps.sh         # Git Bash / macOS / Linux：只装缺的 + 打印系统依赖指引
bash scripts/install_deps.sh --conda # 用 conda 补 poppler
powershell -File scripts\install_deps.ps1   # Windows
```

装完它会自动复检。**任何降级项都必须写进交付说明的「环境」一节**，不许静默通过。

---

## 快速开始

```bash
# 1 环境
python scripts/env_check.py

# 2 依赖路径（别人把 4 个子 skill 放同级目录就无需配置）
python scripts/resolve_paths.py

# 3 用起来（在对话里直接说即可）
#   「读这篇 paper.pdf，给我一份总结报告，并回答 XX 基因哪些位点值得改造」
#   「把这篇文章做一个 12 页的组会汇报 PPT」
```

---

## 目录结构

```
paper-report-assistant/
├── SKILL.md                       # 入口总则：铁律、启动顺序、两分支调度
├── README.md                      # 本文件
├── paths.yaml                     # 依赖路径表（环境变量 + 自动探测 + 兜底）
├── scripts/
│   ├── env_check.py               # 四层环境检测 + 阻塞/降级判定
│   ├── env_check.sh / .ps1        # bash / powershell 入口
│   ├── install_deps.sh / .ps1     # 缺失依赖自动安装
│   ├── resolve_paths.py           # 子 skill 与资产解析
│   ├── fill_template.py           # 骨架 → 成品 HTML；--strict / --check / --images / --footer
│   ├── style_lint.py              # R1–R5 语体自检（--aws 追加套话审计）
│   ├── figure_diff.py             # 图注全集 vs 已检出 的差集校验
│   └── package_skill.py           # 上架门禁：frontmatter 六项 + 目录层级 + 出 zip
├── references/
│   ├── routing.md                 # T0 二分 / T1 / T2 / 禁止路由 / 降级
│   ├── style-spec.md              # 语体规范（§1 原样内置，禁止改写）
│   ├── report-branch.md           # 写作汇总：五层调度、结构映射、图表契约
│   ├── ppt-branch.md              # PPT：管线、取图流水线、图页契约、反模式
│   └── env-matrix.md              # 依赖清单与判定规则
├── templates/                     # 编辑部杂志 3 件套（平铺：根目录/一级目录/文件）
│   ├── 模板说明.md                # 58 变量字典 + 生成规则
│   ├── 骨架.html                  # 纯结构（{{变量}} 高亮）
│   └── 完整示例.html              # 填好的成品，对照看写作粒度
└── prompts/
    ├── report-prompt.md           # 写作汇总分支作业单
    └── ppt-prompt-pack.md         # PPT 提示词包（P0–P6）
```

> 目录层级只有「根目录 / 一级目录 / 文件」三层，符合开放平台的两级结构限制（原先的三级 `references/templates/editorial-magazine/` 已平铺为 `templates/`）。

---

## 配置（paths.yaml）

三级解析，命中即停：

| 级 | 做法 | 举例 |
|---|---|---|
| 1 | 环境变量指向绝对目录（**优先级最高**） | `PRA_SLIDE_MAKER=D:\skills\slide-maker` |
| 2 | 在 `search_roots` 下按 `candidates` 自动探测（要求 `markers` 全部存在） | 把 4 个 skill 与本体放同一目录 |
| 3 | `fallback` 里的本机兜底路径 | 仅对写死的那台机器有效 |

可用环境变量：`PRA_SKILLS_ROOT`、`PRA_ACADEMIC_WRITING_SKILLS`、`PRA_NATURE_PAPER_XRAY`、`PRA_PAPER_ANALYZER`、`PRA_SLIDE_MAKER`、`PRA_PYTHON`。

改完用 `python scripts/resolve_paths.py` 复核；`--parser builtin` 可在没有 PyYAML 的机器上验证解析是否仍可用。

---

## 上架打包（开放平台）

平台对 skill 包有两条硬规则，踩中任一条都会在解析阶段被打回：

| 规则 | 要求 | 本包的处理 |
|---|---|---|
| 目录层级 | 只允许「根目录 / 一级目录 / 文件」，**三级目录直接失败** | 模板三件套平铺在 `templates/`，最深两级 |
| frontmatter | 六项必填：`name`(kebab-case，须与目录名一致) / `display_name` / `display_name_en` / `description_zh` / `description_en` / `version` | 全部已填，`name: paper-report-assistant` |

一条命令完成校验与打包（校验不过不会出包，避免把错的传上去）：

```bash
python scripts/package_skill.py              # 校验 + 出 zip（SKILL.md 在包根）
python scripts/package_skill.py --check-only # 只校验
python scripts/package_skill.py --with-folder # 平台要求外层再套一个同名文件夹时用
```

它会逐项打印六项 frontmatter 与目录层级，并顺手提示「半角冒号+空格」这类会让 YAML 解析失败的写法。

---

## 两条分支的差别（一句话版）

| | 写作汇总 | PPT 制作 |
|---|---|---|
| 产物 | 单文件 HTML（可打印 PDF） | `.pptx` + 演讲者备注 |
| 语体 | 强制 R1–R5 + 文末自检行 | P5 的口语串词（不复述幻灯片） |
| 结构 | 编辑部杂志 7 栏目（01–07） | slide-maker 的访谈→计划→构建管线 |
| 图 | 原图占位框 + "因此怎样"式图注 | 原图 ≥45% 画幅宽 + 三件套 |
| 关键闸 | `style_lint.py` + `fill_template.py --check` | `plan_wordcount` + `lint_deck` + critic |
| 互相关系 | **不借用** | **不借用**（两条独立管线） |

---

## 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `resolve_paths.py` 报某 skill 未找到 | 子 skill 不在此级目录，或副本残缺 | 放同级目录，或设对应环境变量；残缺副本请换完整的 |
| `soffice` 找不到 | 装了但不在 PATH | 用绝对路径，如 `C:\Program Files\LibreOffice\program\soffice.com` |
| PPT 图标失败 | 无 Chrome/Edge 且无 cairosvg | 装其一；都没有就跳过图标（**不许用 emoji 顶替**） |
| `pdftotext` 能用但某天突然全断 | poppler 来自 conda，conda 升级/卸载连带断链 | 独立装 poppler，或重新 `conda install -c conda-forge poppler` |
| 装了包却不生效 | 机器上有多个 Python | 认 `sys.executable`（`env_check.py` 会打印），用它重装 |
| PDF 读不出文字 | 扫描件/图片型 PDF | 明确告知用户要文本版或 OCR，**不许凭想象写内容** |
| PPT 少了两张图 | 图注跨页导致静默漏检 | 跑 `figure_diff.py` 求差集，漏的走 `page` + `crop_helper` 回退 |
| 报告残留 `{{变量}}` | 没走 `--strict` | 重跑 `fill_template.py --strict`；`--check` 会告诉你漏了哪几个 |

---

## 来源与边界

- 四个子 skill 的版本与能力边界见 `references/routing.md` 与 `references/env-matrix.md`；**它们的内部流程不是本 skill 的流程**，被覆盖的硬标准见 `references/report-branch.md` §2。
- 「编辑部杂志」模板是本 skill 的自有资产（四个子 skill 里都没有），随包分发，不依赖任何 CDN。
- 本 skill 不做：论文写作辅导、投稿审稿、文献检索、图的重新绘制。
