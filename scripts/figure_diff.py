#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""figure_diff.py — PPT 分支的「差集校验」执行器（必做步骤，不许跳过）。

问题背景（实测）：slide-maker 的 extract_pdf.py 以图注为锚点向上生长，
论文图注跨页时（Cell 双栏常见）会**安静地少给你图**，不报错。
所以必须用"正文图注全集 − 已检出集合"求差集，漏检的逐张走 page + crop_helper 回退。

用法：
  # 列出论文里所有图注及其所在页（全集）
  python figure_diff.py --pdf paper.pdf

  # 差集校验：detected 用逗号写，或指向一个装着 fig*.png 的目录
  python figure_diff.py --pdf paper.pdf --detected "1,2,3,5,6"
  python figure_diff.py --pdf paper.pdf --detected-dir ./figs

  # 机器读
  python figure_diff.py --pdf paper.pdf --detected "1,2,3" --json

退出码：0 无漏检；1 有漏检（必须走回退取图后再交差）；2 无法读取 PDF。
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

CAP_RE = re.compile(r"(?im)^[ \t]*(?:Figure|Fig\.?|图)\s*([0-9]{1,2})\s*[.:：|]")
NAME_RE = re.compile(r"(?:fig(?:ure)?[ _-]?)([0-9]{1,2})", re.IGNORECASE)


def read_pages(pdf: Path):
    """返回 [(页码, 文本)]；优先 pymupdf，退回 pdftotext -layout。"""
    try:
        import pymupdf  # type: ignore
    except Exception:
        try:
            import fitz as pymupdf  # type: ignore
        except Exception:
            pymupdf = None

    if pymupdf is not None:
        try:
            with pymupdf.open(str(pdf)) as doc:
                return [(i + 1, doc[i].get_text("text")) for i in range(doc.page_count)], "pymupdf"
        except Exception as e:
            return [], "pymupdf-error:%s" % e

    exe = shutil.which("pdftotext")
    if not exe:
        return [], "no-reader"
    try:
        out = subprocess.run([exe, "-layout", "-enc", "UTF-8", str(pdf), "-"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        if out.returncode:
            return [], "pdftotext-error"
        pages = out.stdout.split("\f")
        if pages and not pages[-1].strip():
            pages.pop()
        return [(i + 1, t) for i, t in enumerate(pages)], "pdftotext"
    except Exception as e:
        return [], "pdftotext-error:%s" % e


def collect_captions(pages):
    found = {}
    for pno, text in pages:
        for m in CAP_RE.finditer(text):
            num = int(m.group(1))
            if num < 1 or num > 99:
                continue
            # 排除 "Figure 1 and Figure 2" 这类引用之外的噪声：正文引用也会命中，
            # 所以只记录页号，供人工/脚本定位回退页，不做"是否真图注"的判断。
            found.setdefault(num, set()).add(pno)
    return {k: sorted(v) for k, v in sorted(found.items())}


def candidate_pages(pdf, captions):
    """Rank adjacent visual pages ahead of a text-only caption page. Hints only."""
    hints = {n: list(pages) for n, pages in captions.items()}
    try:
        import pymupdf
        with pymupdf.open(str(pdf)) as doc:
            def visual(i):
                page = doc[i-1]
                return any(b["bbox"][2] - b["bbox"][0] > page.rect.width * .15
                           and b["bbox"][3] - b["bbox"][1] > page.rect.height * .08
                           for b in page.get_image_info()) or len(page.get_drawings()) > 50

            for n, pages in captions.items():
                for i in pages:
                    if not visual(i):
                        nearby = [j for j in (i-1, i+1) if 1 <= j <= len(doc) and not any(j in v for v in captions.values()) and visual(j)]
                        hints[n] = list(dict.fromkeys(nearby + hints[n]))
    except (ImportError, RuntimeError, ValueError, OSError, AttributeError):
        pass
    return hints


def parse_detected(detected, detected_dir):
    nums = set()
    for chunk in (detected or ""):
        for piece in re.split(r"[,\s;]+", chunk):
            if piece.isdigit():
                nums.add(int(piece))
    if detected_dir:
        d = Path(detected_dir)
        if not d.is_dir():
            raise SystemExit("✗ --detected-dir 不是目录: %s" % d)
        for f in d.iterdir():
            if f.is_file() and f.suffix.lower() in {".png",".jpg",".jpeg",".webp",".tif",".tiff"} and f.stat().st_size:
                # slide-maker p8_fig_7 is an unnamed region, not Figure 7.
                if re.fullmatch(r"p\d+_fig_\d+", f.stem, re.I):
                    continue
                m = NAME_RE.search(f.stem)
                if m:
                    nums.add(int(m.group(1)))
    return sorted(nums)


def main(argv=None):
    ap = argparse.ArgumentParser(description="图注全集 vs 已检出 的差集校验")
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--detected", action="append", default=[], help='如 "1,2,3,5,6"（可多次）')
    ap.add_argument("--detected-dir", help="装着 figN.png 的目录")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-fail", action="store_true", help="有漏检也返回 0（只报告）")
    args = ap.parse_args(argv)

    pdf = Path(args.pdf)
    def fail(message):
        print(json.dumps({"ok": False, "error": message}, ensure_ascii=False) if args.json else message)
        return 2

    if not pdf.is_file():
        return fail("PDF 不存在: %s" % pdf)
    if args.detected_dir and not Path(args.detected_dir).is_dir():
        return fail("无效的图片目录")

    pages, reader = read_pages(pdf)
    if not any(t.strip() for _, t in pages):
        return fail("无法读取 PDF 文本（reader=%s）。扫描件需 OCR。" % reader)

    captions = collect_captions(pages)
    if not captions:
        msg = "未识别主图图注，需人工确认无图、图注格式或 OCR"
        return fail(msg)
    full = sorted(captions)
    detected = parse_detected(args.detected, args.detected_dir)
    missing = [n for n in full if n not in detected] if detected else list(full)
    extra = [n for n in detected if n not in full]

    hints = candidate_pages(pdf, captions)
    result = {"candidate_pages": hints, "pdf": str(pdf), "reader": reader, "pages": len(pages),
              "captions": captions, "full_set": full,
              "detected": detected, "missing": missing, "extra": extra,
              "ok": not missing}

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if (result["ok"] or args.no_fail) else 1

    print("图注差集校验  %s" % pdf.name)
    print("  读取器 %s · %d 页 · 图注全集 %d 张: %s" % (reader, len(pages), len(full),
                                                    ", ".join("F%d" % n for n in full) or "无"))
    print("")
    print("  图号 | 检出 | 图注出现的页")
    print("  -----+------+-------------------")
    for n in full:
        mark = "✓ " if n in detected else "✗ "
        print("  F%-3d | %s  | %s" % (n, mark, ", ".join("p%d" % p for p in captions[n])))

    if extra:
        print("\n  ! 检出了全集里没有的图号: %s —— 多半是页眉横条误检或图号识别错"
              % ", ".join("F%d" % n for n in extra))
    if not detected:
        print("\n  （未提供 --detected，以上只是全集清单；下一步把 extract_pdf figures 的结果传进来求差集）")

    if missing:
        print("\n  ✗ 漏检 %d 张: %s" % (len(missing), ", ".join("F%d" % n for n in missing)))
        print("    逐张走回退：")
        for n in missing:
            pages_hint = hints[n]
            print("      F%-3d → python <slide-maker>/scripts/extract_pdf.py page \"%s\" %s _p.png"
                  % (n, pdf.name, pages_hint[0]))
            print("            python <slide-maker>/scripts/crop_helper.py grid _p.png _grid.png")
            print("            python <slide-maker>/scripts/crop_helper.py crop _p.png fig%d.png a b c d --frac" % n)
        print("\n    并且在交付说明里写明「哪几张是回退取的」。")
        return 0 if args.no_fail else 1

    print("\n✓ 无漏检（%d/%d）" % (len(full), len(full)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
