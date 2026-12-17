#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fill_template.py — 把「编辑部杂志」骨架 HTML 填成成品报告，并做交付前硬校验。

骨架里有 58 个 {{变量}}。本脚本不负责"写内容"，只负责"把内容可靠地放进去"：

  # 1) 生成待填的变量清单（空壳 JSON，照着填）
  python fill_template.py --scaffold-values report.json

  # 2) 填值 → 出成品（strict：58 个变量必须全填，缺一个就报错）
  python fill_template.py --values report.json --out 报告.html --strict

  # 3) 校验一份已生成的 HTML（查残留占位符、标签配平、栏目锚点）
  python fill_template.py --check 报告.html

约定：values 里的字符串按原样插入（允许携带 <b>/<table> 等白名单标签，见模板说明 §5）。
纯文本值请自行转义，或加 --escape 让脚本统一转义（此时禁用标签）。
"""

from __future__ import annotations

import argparse
import html as html_mod
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
DEFAULT_TPL = SKILL_ROOT / "templates" / "骨架.html"
VAR_RE = re.compile(r"\{\{([A-Za-z0-9_]+)\}\}")

# 变量分组，仅用于 scaffold 与报错时的可读性（顺序无关，以骨架实际出现为准）
GROUPS = {
    "01 头部元信息": ["p_title_cn", "p_title_en", "p_authors", "p_affiliation", "p_venue", "p_year",
                  "p_doi", "skill_name", "read_date", "oneline_position", "keywords", "my_tags"],
    "02 速览": ["contrib_1", "contrib_2", "contrib_3", "triad_problem", "triad_method", "triad_result",
             "use_case", "not_use_case", "answer_short", "answer_evidence",
             "score_importance", "score_importance_pct", "score_relevance", "score_relevance_pct",
             "score_repro", "score_repro_pct"],
    "03 深度精读": ["bg_motivation", "rq_hypothesis", "prereq_list", "workflow_list", "fig1_caption",
                "module_A", "module_B", "module_C", "formula_1", "formula_1_note", "formula_2",
                "formula_2_note", "symbol_table", "exp_setup", "main_results", "ablation", "author_limits"],
    "04 复现": ["workflow_table", "cmd_block_1", "cmd_block_2", "fig2_caption", "fig3_caption"],
    "05 问答": ["qa_blocks"],
    "06 沉淀": ["reusable_table", "hardware_table", "no_drylab_note"],
    "07 附录": ["glossary_table", "figure_index_table", "fig4_caption", "bibtex"],
}

SECTION_KEYS = ["s1", "s2", "s3", "s4", "s5", "s6", "s7"]


def load_vars(tpl_text):
    return sorted(set(VAR_RE.findall(tpl_text)))


PH_DIV = re.compile(r'<div class="ph">.*?</div>', re.S)
PH_VAR_SPAN = re.compile(r'<span class="ph-var">(.*?)</span>', re.S)
PH_ROW = re.compile(r'<p class="ph-row">.*?</p>', re.S)
FOOT = re.compile(r'<div class="foot">.*?</div>', re.S)
OLD_DEMO = '<span class="demo">模板骨架 · 变量占位</span>'
FIG_CSS = 'img.figimg{width:100%;display:block;border:1px solid var(--line);background:#fff}\n'


def to_data_uri(path):
    """本地图片 → data URI（单文件 HTML 不依赖外部路径）。"""
    import base64
    import mimetypes
    p = Path(path)
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    return "data:%s;base64,%s" % (mime, base64.b64encode(p.read_bytes()).decode("ascii"))


def finalize(text, images=None, demo=None, footer=None):
    """把"给编辑看的骨架"变成"给人读的成品"：
       1) 拆掉 {{变量}} 外层的橙色高亮 span
       2) 删掉填表提示行（.ph-row）
       3) 按出现顺序把 .ph 虚线框换成真图（images: {"fig1": "path|datauri", ...}）
       4) 顶栏徽标换成论文标识
    """
    text = PH_VAR_SPAN.sub(r"\1", text)
    text = PH_ROW.sub("", text)
    if not images:
        text = PH_DIV.sub("", text)
    if not demo:
        demo = "论文精读"
    if demo:
        text = text.replace(OLD_DEMO, '<span class="demo">%s</span>' % demo)
    if images:
        order = []

        def repl(m):
            order.append(1)
            key = "fig%d" % len(order)
            src = images.get(key)
            if not src:
                return ""
            if not str(src).startswith("data:"):
                src = to_data_uri(src)
            return '<img class="figimg" alt="%s" src="%s">' % (key, src)

        text = PH_DIV.sub(repl, text)
    if not footer:
        footer = "论文精读报告"
    if footer:
        text = FOOT.sub('<div class="foot">%s</div>' % footer, text, count=1)
    text = text.replace("</style>", FIG_CSS + "</style>", 1)
    return text


def validate_html(text):
    """返回 (errors, warnings)。errors 必须为 0 才算可交付。"""
    errors, warnings = [], []

    left = sorted(set(VAR_RE.findall(text)))
    if PH_DIV.search(text) or OLD_DEMO in text:
        errors.append("残留编辑用图框或模板标记")
    if left:
        errors.append("残留占位符 %d 个: %s" % (len(left), ", ".join("{{%s}}" % v for v in left)))

    for tag in ("html", "body", "head"):
        if text.lower().count("<%s" % tag) != text.lower().count("</%s>" % tag):
            errors.append("<%s> 标签未配平" % tag)
    if text.lower().count("<details") != text.lower().count("</details>"):
        errors.append("<details> 未配平（检查折叠面板与 04 节两个嵌套块）")

    missing_sec = [k for k in SECTION_KEYS if text.count('data-sec="%s"' % k) != 1 or text.count('id="%s"' % k) != 1]
    if missing_sec:
        errors.append("缺少栏目锚点: %s（侧栏 7 项必须一一对应）" % ", ".join(missing_sec))
    if 'class="fold"' not in text:
        warnings.append("未发现 details.fold —— 03–07 应为折叠面板")
    if 'class="ev"' not in text:
        errors.append("未发现 .ev 证据块 —— 模板要求原文证据标红并带锚点")
    if 'class="grade"' not in text:
        warnings.append("未发现 .grade 分档声明 —— 05 节开头声明应原样保留")
    return errors, warnings


def main(argv=None):
    ap = argparse.ArgumentParser(description="填写编辑部杂志 HTML 模板并校验")
    ap.add_argument("--template", default=str(DEFAULT_TPL))
    ap.add_argument("--values", help="变量值 JSON 文件")
    ap.add_argument("--out", help="输出的 HTML 路径")
    ap.add_argument("--scaffold-values", metavar="PATH", help="生成空壳 values JSON")
    ap.add_argument("--check", metavar="HTML", help="只校验已有的 HTML")
    ap.add_argument("--list-vars", action="store_true")
    ap.add_argument("--strict", action="store_true", help="58 个变量必须全部填值")
    ap.add_argument("--escape", action="store_true", help="对所有值做 HTML 转义（禁用标签）")
    ap.add_argument("--images", default="",
                    help='按占位框顺序配图，如 "fig1=D:/f1.jpg;fig3=D:/f3.jpg"（自动转 data URI）')
    ap.add_argument("--demo", help="顶栏徽标文字（通常写论文短名 + 期刊年份）")
    ap.add_argument("--footer", help="页面底部那一行（约定在此处写『自检：命中 N 处，已改写。』）")
    ap.add_argument("--no-finalize", action="store_true",
                    help="保留骨架原样（高亮 span / 提示行 / 虚线框），仅供检查，不用于交付")
    args = ap.parse_args(argv)

    tpl_path = Path(args.template)
    if not tpl_path.exists():
        print("✗ 模板不存在: %s" % tpl_path)
        return 2
    tpl = tpl_path.read_text(encoding="utf-8")
    names = load_vars(tpl)

    if args.list_vars:
        print("模板: %s" % tpl_path)
        print("变量: %d 个" % len(names))
        for g, keys in GROUPS.items():
            got = [k for k in keys if k in names]
            print("  %-12s %2d 个: %s" % (g, len(got), ", ".join(got)))
        extra = [n for n in names if n not in {k for v in GROUPS.values() for k in v}]
        if extra:
            print("  未分组: %s" % ", ".join(extra))
        return 0

    if args.check:
        text = Path(args.check).read_text(encoding="utf-8")
        errors, warnings = validate_html(text)
        for w in warnings:
            print("  ! %s" % w)
        for e in errors:
            print("  ✗ %s" % e)
        if not errors:
            print("✓ 校验通过（%d 字节，%d 个栏目锚点齐全）" % (len(text.encode('utf-8')), len(SECTION_KEYS)))
        return 0 if not errors else 1

    if args.scaffold_values:
        values = {n: "" for n in names}
        for n in names:
            if n.endswith("_pct"):
                values[n] = "0"
            elif n.startswith("score_"):
                values[n] = "未评"
            elif n in ("skill_name",):
                values[n] = "paper-report-assistant"
        Path(args.scaffold_values).write_text(
            json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
        print("✓ 已生成待填清单: %s（%d 个变量）" % (args.scaffold_values, len(names)))
        return 0

    if not (args.values and args.out):
        ap.print_help()
        return 64

    values = json.loads(Path(args.values).read_text(encoding="utf-8"))
    filled, missing = {}, []
    for n in names:
        v = values.get(n)
        if v is None or (isinstance(v, str) and v.strip() == ""):
            missing.append(n)
            filled[n] = ""
        else:
            filled[n] = html_mod.escape(str(v), quote=False) if args.escape else str(v)

    if all(filled.get("score_" + k) == "未评" for k in ("relevance","importance","repro")):
        tpl = re.sub(r"<h3>阅读评价.*?</section>", "</section>", tpl, count=1, flags=re.S)
    if missing and args.strict:
        print("✗ strict 模式下有 %d 个变量未填: %s" % (len(missing), ", ".join(missing)))
        return 1
    if missing:
        print("! 以下变量为空（将留空）: %s" % ", ".join(missing))

    out_text = VAR_RE.sub(lambda m: filled.get(m.group(1), ""), tpl)

    images = {}
    for pair in [x for x in args.images.split(";") if x.strip()]:
        k, _, v = pair.partition("=")
        images[k.strip()] = v.strip()
    unknown = set(images) - {"fig%d" % (i+1) for i in range(len(PH_DIV.findall(tpl)))}
    if unknown:
        ap.error("无对应图槽: " + str(sorted(unknown)))
    if not args.no_finalize:
        out_text = finalize(out_text, images, args.demo, args.footer)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(out_text, encoding="utf-8")

    errors, warnings = validate_html(out_text)
    for w in warnings:
        print("  ! %s" % w)
    for e in errors:
        print("  ✗ %s" % e)
    if errors:
        print("✗ 已写出 %s，但有 %d 处硬问题未过。" % (out_path, len(errors)))
        return 1
    print("✓ 已写出 %s（%d 字节，58 变量无残留）" % (out_path, len(out_text.encode("utf-8"))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
