---
name: paper-report-assistant
display_name: 论文总结汇报助手
display_name_en: Paper Report Assistant
version: 1.0.0
description_zh: >-
  读一篇论文，产出「能读的报告」或「能讲的 PPT」。一个入口先判断你要的是写作汇总还是组会汇报，
  再调度四个子 skill 完成：理解论文 → 按科研语体规范（证据挂载、禁用套话）写报告并套「编辑部杂志」
  HTML 模板，或用 slide-maker 直接从 PDF 裁原图做出带演讲者备注的 PPT。启动时自动检测并安装环境，
  依赖路径自动探测，无需手改。
description_en: >-
  Turn a paper into either a readable research report (single-file HTML styled with an editorial
  magazine template, written under a strict evidence-first style spec) or a presentation-ready
  .pptx built by slide-maker with figures cropped straight from the source PDF. One entry point
  routes between the report branch and the deck branch, then dispatches four sub-skills. Detects
  and installs missing dependencies, and resolves sub-skill paths automatically.
description: >-
  论文总结汇报助手：把一篇论文变成「能读的报告」或「能讲的 PPT」，用户只对一个入口说话即可。
  用于 总结论文、论文精读报告、生成总结报告、论文解读长文、HTML 报告、组会汇报 PPT、
  把这篇文章做成 PPT、讲稿、答辩/文献汇报、论文里的图放进 PPT、回答论文相关问题。
  先判断需求属于「写作汇总」还是「PPT 制作」，再调度 nature-paper-xray / paper-analyzer /
  academic-writing-skills / slide-maker 四个子 skill：写作汇总分支强制内置科研语体规范
  （R1–R5）并使用「编辑部杂志」HTML 模板；PPT 分支用 slide-maker 一条管线，从 PDF 裁原图上片。
  启动时自动检测并安装环境，依赖路径由 paths.yaml 自动探测，无需手改。
---

# paper-report-assistant · 论文总结汇报助手

一个入口，两条互不借用的管线：

```
用户需求
   │
   ├─ T0 二分（格式词 > 目的词；模糊只问一次）─────────────── references/routing.md
   │
   ├─【写作汇总】能读的报告（HTML，可打印 PDF）
   │    ① nature-paper-xray        理解层：作者路径 / 承重判断 / 证据边界
   │    ② paper-analyzer(academic) 结构层：九段路标 + 参数颗粒度（模板与 R2/R4 一律弃用）
   │    ③ 自有语体规范 R1–R5        表达层（硬约束）──────── references/style-spec.md
   │    ④ style_lint + aws 审计     质检层：挑毛病，不改写
   │    ⑤ 编辑部杂志模板            呈现层（单文件 HTML，无 CDN）
   │
   └─【PPT 制作】能讲的 .pptx
        slide-maker（唯一实现）
          ├ 预置访谈五轴 → CHECKPOINT 变 FYI
          ├ extract_pdf.py 取图 + figure_diff.py 差集校验
          ├ 图页三件套（证明什么 / 看哪里 / 别读错）
          └ plan_wordcount + lint + critic 三道闸
```

---

## 铁律（违反任一条即失败）

1. **T0 必须在任何子 skill 调用之前完成。** 不许先做报告再说"顺便转成 PPT"；不许把 PPT 说成"报告导出的附件"。
2. **两条管线互不借用产物。** PPT 不参考 HTML 模板，报告不套 PPT 的设计；共享的只有"同一次阅读"。
3. **只用这四个子 skill 的实现，不许自己重写一份。** 子 skill 没解析到，按 `paths.yaml` 修路径，不许绕开。
4. **论文里没有的内容不许上报告/上片子。** 每个数字、条件、统计量都要能回到原文；材料缺就写"材料未提供"。
5. **论文的图不许重绘。** 只能从 PDF 裁；裁不出来就留占位框并写明来源图号。
6. **报告必须过 `style_lint.py` 硬问题、`fill_template.py --check` 两项检查**；PPT 必须过 P6 的 10 条自检。
7. **环境缺失不许静默通过。** 降级项必须写进交付说明的「环境」一节。

---

## 启动顺序

### Step 0 · 环境（每次都跑，别省）

```bash
python <skill>/scripts/env_check.py            # 人读；--json 机器读；--branch report|ppt 只看一条
```

- 返回 `0` 完备 → 继续；`1` 有降级 → 记下，交付说明里写明；`2` 有阻塞 → 先修，或明确告诉用户卡在哪。
- 缺东西就装（只装缺的，不许装 requirements 之外的包）：

```bash
bash <skill>/scripts/install_deps.sh          # Git Bash / macOS / Linux
powershell -File <skill>\scripts\install_deps.ps1   # Windows
bash <skill>/scripts/install_deps.sh --conda  # 用 conda 补 poppler
```

- 依赖路径由 `paths.yaml` 三级解析（环境变量 → 自动探测 → 兜底），别人把子 skill 放同级目录即可：

```bash
python <skill>/scripts/resolve_paths.py       # 看解析结果；--json 供上层消费
```

### Step 1 · T0 二分

照 `references/routing.md` §T0 的 6 条判序，**命中即停**。核心：**交付格式词 > 目的词**。
两类都像、或都不命中时，只问一次（问法固定，不许自创）：

> 「你要的是一份**能读的报告**（网页/文档），还是一份**能讲的 PPT**？两个都要的话我按先报告、后 PPT 出两份。」

判定结论用一句话说给用户（"按能读的报告来做"），不摆判据表。

### Step 2 · 进分支

| 分支 | 读这份 | 执行提示 |
|---|---|---|
| 写作汇总 | `references/report-branch.md` | `prompts/report-prompt.md` |
| PPT 制作 | `references/ppt-branch.md` | `prompts/ppt-prompt-pack.md`（P0–P6 顺序拼） |

---

## 文件地图（按需读，不要一次读完）

| 文件 | 什么时候读 |
|---|---|
| `references/routing.md` | 每次先判分支时；遇到"两个都要"、复合词、跨界需求时 |
| `references/style-spec.md` | 写报告前**必读**；`§1` 是原样内置的规范正文，禁止改写 |
| `references/report-branch.md` | 写作汇总分支全程；结构映射、被覆盖的硬标准、图表契约都在这里 |
| `references/ppt-branch.md` | PPT 分支全程；取图流水线、图页契约、反模式 |
| `references/env-matrix.md` | 环境判定有争议时；判定规则以它为准 |
| `templates/` | 填报告时：`模板说明.md`（58 变量字典）+ `骨架.html` + `完整示例.html` |
| `prompts/report-prompt.md` | 写作汇总分支的作业单 |
| `prompts/ppt-prompt-pack.md` | PPT 分支的提示词包 |
| `paths.yaml` | 路径不对时 |

## 脚本

| 脚本 | 作用 |
|---|---|
| `scripts/env_check.py` | 四层环境检测 + 阻塞/降级判定（`.sh` / `.ps1` 为壳） |
| `scripts/install_deps.sh` / `.ps1` | 只装缺失依赖 + 系统依赖指引 + 装完复检 |
| `scripts/resolve_paths.py` | 按 `paths.yaml` 解析子 skill 与资产 |
| `scripts/fill_template.py` | 骨架 → 成品 HTML；`--strict` 全填、`--images` 配图、`--footer` 写自检行、`--check` 校验 |
| `scripts/style_lint.py` | R1–R5 自检；`--aws` 追加套话审计（参考级，不计硬问题） |
| `scripts/figure_diff.py` | 图注全集 vs 已检出 的差集校验（防静默少图） |
| `scripts/package_skill.py` | 上架前门禁：校验 frontmatter 六项与目录层级，通过后出 zip |

---

## 四条禁止路由（详细证据见 `routing.md`）

1. 禁止把「总结论文」交给 `academic-writing-skills` 单独执行（它会跑成审稿，出一份审计报告）。
2. 禁止在论文无公开代码时执行 `paper-analyzer` 的 Round 2（先查 `Data and code availability`）。
3. 禁止把 `nature-paper-xray` 的 Markdown 直接当 HTML 交付。
4. 禁止让 `academic-writing-skills` 的 Blueprint 闸门出现在无头流程里（会永久停在等确认）。

## 交付形态

- **报告**：单文件 HTML（浏览器可开，打印即成 PDF）+ 一段交付说明（交付物 / 读了什么 / 环境降级 / 自检命中数）。
- **PPT**：`.pptx`（原生形状 + 演讲者备注）+ P6 的 10 条自检回答。

## 不做什么

- 不做论文写作辅导、不做投稿审稿、不做文献检索（各自有专门的 skill）。
- 不重绘论文图、不生成"示意图"补空缺、不用 emoji 顶替图标。
- 不改客户指定的模板结构去迁就默认模板；客户有要求时以客户为准，但 R1–R5 与 `.ev` 锚点不让步。
