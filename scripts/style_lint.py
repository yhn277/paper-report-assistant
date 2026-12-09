#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""style_lint.py — 按 references/style-spec.md 的 R1–R5 审一份报告（HTML 或纯文本）。

这是"质检层"的确定性部分：只挑毛病，不改写。改写归语体规范那一侧。

  python style_lint.py 报告.html                 # 人读
  python style_lint.py 报告.html --json          # 机器读
  python style_lint.py 报告.html --aws           # 追加 academic-writing-skills 的套话审计
  python style_lint.py 报告.html --soft          # 全部降为提示，退出码恒 0

检查项：
  R1  禁用句式（分两档：命中即错 / 需人工判断）
  R2  结论句证据缺失（报告 .ev 覆盖密度 + 无锚点的"表明/证明"句）
  R3  "显著/大幅"等评价词没有统计量
  R5  段落句数 > 4
  S   自检行 `自检：命中 N 处，已改写。` 是否在；模板占位符是否残留

退出码：0 无硬问题；1 有硬问题；2 输入不可读。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
sys.path.insert(0, str(HERE))

# 命中即错（§1 的 R1 黑名单里无歧义的部分）
R1_HARD = [
    "这不是一次简单的", "不仅仅是", "不仅是", "更是", "与其说", "不如说",
    "的跃迁", "的跨越", "标志着", "折射出", "昭示着", "让我们看到",
    "奠定了坚实基础", "奠定坚实基础", "提供了全新范式", "打开了一扇", "打开了新窗口",
    "具有里程碑意义", "填补空白", "填补了空白",
    "值得关注的是", "不难发现", "显而易见", "综上所述", "众所周知",
]
# 需人工判断（语境里可能成立，出现即提示复核）
R1_SOFT = [
    "意味着", "首次实现", "重大突破", "在当今", "背景下", "随着", "的快速发展",
    "至关重要", "深入探讨", "值得注意的是",
]
EVAL_WORDS = ["显著", "大幅", "优于", "突破", "极大", "明显"]
# 四类证据：数值 / 实验条件 / 图表编号 / 文献出处。数字本身即"数值"，故 \d 也算。
STAT_HINT = re.compile(r"(p\s*[=<>]\s*0?\.\d+|p\s*值|效应量|95%\s*CI|置信区间|β\s*=|r\s*=|n\s*=\s*\d+|"
                       r"SD|SEM|均值|中位|倍|±|图\s*\d|Fig\.?\s*\d|表\s*\d|Table\s*\d|"
                       r"[§第]\s*\d|\d)")
CLAIM_WORDS = ["表明", "证明", "证实", "说明", "显示", "提示", "意味着"]
SELF_CHECK = re.compile(r"自检[：:]\s*命中\s*\d+\s*处[，,]\s*已改写")
TAG_RE = re.compile(r"<[^>]+>")


def to_text(html: str):
    """去掉 script/style 与标签，得到可读正文（保留段落边界）。"""
    s = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html)
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</(p|li|h[1-6]|div|section|details|tr|td|dd|dt|figcaption)>", "\n", s)
    s = TAG_RE.sub("", s)
    s = (s.replace("&nbsp;", " ").replace("&lt;", "<").replace("&gt;", ">")
          .replace("&amp;", "&").replace("&quot;", '"'))
    return s


def split_paras(text):
    out = []
    for raw in text.split("\n"):
        p = raw.strip()
        if len(p) >= 20:  # 太短的当标签残留/标题，不参与句数统计
            out.append(p)
    return out


def split_sentences(p):
    """按句末标点切句。分号是句内并列，不算句子（否则关键词行会被算成 5 句）。"""
    parts = re.split(r"(?<=[。！？!?])", p)
    return [x.strip() for x in parts if x.strip()]


def lint(text, html=None):
    findings = []
    paras = split_paras(text)

    for tier, words, code in (("HARD", R1_HARD, "R1"), ("SOFT", R1_SOFT, "R1?")):
        for w in words:
            hits = [p for p in paras if w in p]
            if hits:
                findings.append({"rule": code, "tier": tier, "word": w,
                                 "message": "命中禁用句式「%s」" % w,
                                 "sample": hits[0][:120]})

    for p in paras:
        ss = split_sentences(p)
        if len(ss) > 4:
            findings.append({"rule": "R5", "tier": "SOFT",
                             "message": "段落 %d 句，超过 R5 的 4 句上限" % len(ss),
                             "sample": p[:120]})

    for p in paras:
        for sent in split_sentences(p):
            if any(w in sent for w in EVAL_WORDS) and not STAT_HINT.search(p):
                findings.append({"rule": "R3", "tier": "SOFT",
                                 "message": "评价词出现但同段无统计量/数值",
                                 "sample": sent[:120]})
                break

    for p in paras:
        for sent in split_sentences(p):
            if any(w in sent for w in CLAIM_WORDS) and not STAT_HINT.search(sent):
                findings.append({"rule": "R2", "tier": "SOFT",
                                 "message": "结论句缺数值/条件/图表号/文献锚点",
                                 "sample": sent[:120]})
                break

    if html is not None:
        n_ev = html.count('class="ev"')
        if n_ev == 0:
            findings.append({"rule": "R2", "tier": "HARD",
                             "message": "全文没有 .ev 证据块 —— 模板要求每条结论带标红锚点"})
        elif n_ev < 5:
            findings.append({"rule": "R2", "tier": "SOFT",
                             "message": ".ev 证据块只有 %d 个（段落 %d 个），密度偏低" % (n_ev, len(paras))})
        if "{{" in html:
            findings.append({"rule": "TPL", "tier": "HARD", "message": "残留模板占位符 {{…}}"})

    if not SELF_CHECK.search(text):
        findings.append({"rule": "S", "tier": "HARD",
                         "message": "缺少文末自检行「自检：命中 N 处，已改写。」"})
    return findings


def run_aws(text, paths_yaml=None):
    """可选：追加 academic-writing-skills 的套话审计。

    只喂纯文本（去掉标签与 CSS），否则它会把 class 名当成"连字符密集句"报一堆噪声。
    """
    try:
        import resolve_paths
        res = resolve_paths.resolve(Path(paths_yaml or (SKILL_ROOT / "paths.yaml")))
        info = (res.get("skills") or {}).get("academic-writing-skills")
        if not info:
            return [{"rule": "AWS", "tier": "INFO", "message": "academic-writing-skills 未解析到，跳过"}]
        aws = Path(info["path"])
        script = aws / "scripts" / "audit_prose_patterns.py"
        if not script.exists():
            return [{"rule": "AWS", "tier": "INFO", "message": "audit_prose_patterns.py 不存在，跳过"}]
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "artifact.txt"
            target.write_text(text, encoding="utf-8")
            state = Path(td) / "state.json"
            state.write_text(json.dumps({"artifacts": [
                {"path": "artifact.txt", "status": "ACTIVE"}]}), encoding="utf-8")
            proc = subprocess.run([sys.executable, str(script), str(state), "--json"],
                                  cwd=str(aws / "scripts"), capture_output=True, text=True,
                                  errors="replace", timeout=120)
        if proc.returncode == 0:
            return []
        try:
            data = json.loads(proc.stdout)
        except Exception:
            return [{"rule": "AWS", "tier": "INFO", "message": "aws 审计输出无法解析: %s"
                     % (proc.stdout or proc.stderr)[:200]}]
        # 该审计器以英文语料为主，中文里会把基因名/术语切成"空词"，故只作参考、不计入需复核
        return [{"rule": "AWS:%s" % f.get("code", "?"), "tier": "INFO",
                 "message": f.get("message", ""), "sample": str(f.get("match", ""))[:120]}
                for f in data.get("findings", [])]
    except Exception as e:
        return [{"rule": "AWS", "tier": "INFO", "message": "aws 审计调用失败: %s" % e}]


def main(argv=None):
    ap = argparse.ArgumentParser(description="按 R1–R5 审报告（HTML 或纯文本）")
    ap.add_argument("path")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--aws", action="store_true", help="追加 academic-writing-skills 套话审计")
    ap.add_argument("--soft", action="store_true", help="全部当提示，退出码恒 0")
    args = ap.parse_args(argv)

    p = Path(args.path)
    if not p.exists():
        print("✗ 文件不存在: %s" % p)
        return 2
    raw = p.read_text(encoding="utf-8", errors="replace")
    is_html = p.suffix.lower() in (".html", ".htm") or "<html" in raw.lower()
    text = to_text(raw) if is_html else raw

    findings = lint(text, html=raw if is_html else None)
    if args.aws:
        findings += run_aws(text)

    hard = [f for f in findings if f["tier"] == "HARD"]
    soft = [f for f in findings if f["tier"] == "SOFT"]
    info = [f for f in findings if f["tier"] == "INFO"]

    if args.json:
        print(json.dumps({"file": str(p), "hard": len(hard), "soft": len(soft),
                          "info": len(info), "findings": findings}, ensure_ascii=False, indent=2))
    else:
        print("语体自检 · %s" % p.name)
        if not findings:
            print("  ✓ 无命中")
        for f in hard:
            print("  ✗ [%s] %s" % (f["rule"], f["message"]))
            if f.get("sample"):
                print("       …%s" % f["sample"])
            if f.get("word"):
                print("       出现次数见正文；按 §3 快查表改写")
        for f in soft:
            print("  ! [%s] %s" % (f["rule"], f["message"]))
            if f.get("sample"):
                print("       …%s" % f["sample"])
        if info:
            print("")
            print("  -- 参考（academic-writing-skills 审计，英文导向，基因名/术语会造成噪声，逐条判断）--")
            for f in info:
                print("  · [%s] %s" % (f["rule"], f["message"]))
                if f.get("sample"):
                    print("       …%s" % f["sample"])
        print("")
        print("  硬问题 %d · 需复核 %d · 参考 %d" % (len(hard), len(soft), len(info)))
        if not hard:
            print("  → 可进入交付；把需复核项按 §3 逐条确认后再定稿。")

    if args.soft:
        return 0
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
