#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""env_check.py — 检测本机是否具备 paper-report-assistant 两条分支的运行环境。

检测四层（对应 references/env-matrix.md）：
  L1 解释器   Python 版本 + 真实 sys.executable（多解释器并存时必须打印，否则装的包和跑的包不是同一个）
  L2 二进制   pdftotext / pdftoppm / pdfimages / soffice / Chrome|Edge
  L3 Python 包 pptx / pymupdf / Pillow / matplotlib / numpy / yaml / markdown / docx / openpyxl / cairosvg
  L4 资产     4 个子 skill（经 resolve_paths.py）+ 编辑部杂志 3 件套

用法：
  python env_check.py            # 人读报告
  python env_check.py --json     # 机器读
  python env_check.py --branch report|ppt    # 只看某条分支的判定

退出码：0 两条分支都可正常跑；1 只有降级项；2 存在阻塞项（缺失即不能跑该分支）。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
sys.path.insert(0, str(HERE))

TAG_OK, TAG_MISS, TAG_WARN, TAG_NA = "OK", "MISS", "WARN", "—"

# name: (import 名, pip 名, 最低版本, 谁需要, 缺失后果, 严重度)
PACKAGES = [
    ("python-pptx", "pptx", "python-pptx", "1.0.0", "slide-maker 核心", "PPT 完全跑不了", "block:ppt"),
    ("pymupdf", "pymupdf|fitz", "pymupdf", "1.24.0", "extract_pdf / 取全文 / 抽图", "取图与 PDF 解析全废", "block:ppt"),
    ("Pillow", "PIL", "Pillow", "10.0.0", "图像裁切、证据清单探测", "取图废", "block:ppt"),
    ("matplotlib", "matplotlib", "matplotlib", "3.8.0", "原生图表", "图表降级为静态图", "degrade:ppt"),
    ("numpy", "numpy", "numpy", "1.24.0", "designed_charts 直接 import", "分布图 / 雷达图废", "degrade:ppt"),
    ("PyYAML", "yaml", "PyYAML", "", "配置读取（paths.yaml）", "退回内置解析器，不致命", "degrade:any"),
    ("markdown", "markdown", "markdown", "", "paper-analyzer/generate_html.py（可选）", "降级为手拼 HTML", "degrade:report"),
    ("openpyxl", "openpyxl", "openpyxl", "3.1", "ingest.py sheet", "只在吃 .xlsx 时需要", "degrade:ppt"),
    ("python-docx", "docx", "python-docx", "1.0", "ingest.py doctext", "只在吃 .docx 时需要；论文入口是 PDF，非阻塞", "degrade:ppt"),
    ("cairosvg", "cairosvg", "cairosvg", "2.7", "SVG 光栅化备选路径", "与 Chrome 二选一；两者都缺则图标必失败", "degrade:ppt"),
]

BINARIES = [
    ("pdftotext", ["pdftotext"], [], "取全文最快路径（paper-analyzer R1）", "-v"),
    ("pdftoppm", ["pdftoppm"], [], "整页渲染（取图回退路径）", "-v"),
    ("pdfimages", ["pdfimages"], [], "抽取 PDF 内嵌位图", "-v"),
    ("soffice", ["soffice", "soffice.com"], [
        r"C:\Program Files\LibreOffice\program\soffice.com",
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
        "/usr/bin/soffice", "/usr/lib/libreoffice/program/soffice",
    ], "slide-maker 渲染目检（render_deck.sh）；实测本类机器不在 PATH，必须记绝对路径", "--version"),
    ("ffmpeg", ["ffmpeg"], [], "仅 ingest.py frames 用，本项目不需要", "-version"),
]

BROWSERS = [
    ("Chrome", [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable",
    ]),
    ("Edge", [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/usr/bin/microsoft-edge",
    ]),
    ("Chromium", ["/usr/bin/chromium", "/usr/bin/chromium-browser", "/snap/bin/chromium"]),
]


def _ver(v):
    """'1.2.3' → (1,2,3)，用于最低版本比较；解析不了返回 None。"""
    try:
        return tuple(int(x) for x in str(v).split(".")[:3] if x.isdigit())
    except Exception:
        return None


def _too_old(have, need):
    a, b = _ver(have), _ver(need)
    return bool(a and b and need and a < b)


def find_bin(names, extra=()):
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    for p in extra:
        if Path(p).exists():
            return str(Path(p))
    return None


def probe(cmd, flag, timeout=20):
    """跑一次 --version 取首行；失败返回空串。"""
    if not cmd:
        return ""
    try:
        r = subprocess.run([cmd, flag], capture_output=True, text=True, timeout=timeout,
                           errors="replace")
        txt = (r.stdout or "") + (r.stderr or "")
        return txt.strip().splitlines()[0].strip() if txt.strip() else ""
    except Exception:
        return ""


def check_python():
    impl = sys.implementation.name
    info = {
        "version": "%d.%d.%d" % sys.version_info[:3],
        "version_full": sys.version.split()[0],
        "executable": sys.executable,
        "bits": 64 if sys.maxsize > 2 ** 32 else 32,
        "impl": impl,
        "in_venv": sys.prefix != getattr(sys, "base_prefix", sys.prefix),
        "conda": bool(os.environ.get("CONDA_PREFIX")),
        "ok": sys.version_info >= (3, 10),
    }
    # 并列解释器提示：Windows 常见多个 3.x 并存，装包与跑脚本可能不是同一个
    info["all_on_path"] = []
    for name in ("python", "python3", "py"):
        p = shutil.which(name)
        if p:
            info["all_on_path"].append(p)
    return info


def check_packages():
    import importlib
    import importlib.metadata as md
    import warnings
    rows = []
    for disp, mods, pip_name, need, who, ifmiss, sev in PACKAGES:
        row = {"name": disp, "module": mods, "need": need, "who": who, "ifmiss": ifmiss,
               "severity": sev, "installed": False, "version": "", "tag": TAG_MISS,
               "too_old": False}
        loaded = None
        for mod in mods.split("|"):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                try:
                    loaded = importlib.import_module(mod)
                    break
                except Exception:
                    continue
        row["installed"] = loaded is not None
        if row["installed"]:
            for dist in (pip_name, pip_name.replace("-", "_"), disp):
                try:
                    row["version"] = md.version(dist)
                    break
                except Exception:
                    continue
            if not row["version"]:
                m = sys.modules.get(mods.split("|")[0]) or sys.modules.get(mods.split("|")[-1])
                row["version"] = getattr(m, "__version__", "") or getattr(m, "VersionBind", "")
            row["too_old"] = _too_old(row["version"], need)
            row["tag"] = TAG_WARN if row["too_old"] else TAG_OK
        rows.append(row)
    return rows


def check_binaries():
    rows = []
    for name, names, extra, who, flag in BINARIES:
        path = find_bin(names, extra)
        row = {"name": name, "path": path or "", "who": who,
               "version": probe(path, flag) if path else "",
               "tag": TAG_OK if path else TAG_MISS}
        rows.append(row)

    browsers = []
    for name, paths in BROWSERS:
        p = find_bin([name.lower().replace(" ", "-")], paths)
        if p:
            browsers.append({"name": name, "path": p})
    raster = {"browsers": browsers, "cairosvg": False, "tag": TAG_MISS}
    try:
        import cairosvg  # noqa: F401
        raster["cairosvg"] = True
    except Exception:
        pass
    raster["tag"] = TAG_OK if (browsers or raster["cairosvg"]) else TAG_MISS
    return rows, raster


def check_assets():
    try:
        import resolve_paths
        res = resolve_paths.resolve(SKILL_ROOT / "paths.yaml")
    except Exception as e:  # 解析器自身坏了也要说清楚
        return {"error": str(e), "skills": {}, "assets": {}, "ok": False}
    return res


def verdict(pkg_rows, bin_rows, raster, assets, branch="all"):
    """按 references/env-matrix.md §判定规则 把缺失项分成阻塞 / 降级。"""
    blocking, degraded, notes = [], [], []

    def add(lst, text):
        if text not in lst:
            lst.append(text)

    for r in pkg_rows:
        if r["tag"] == TAG_OK or r["name"] == "cairosvg":
            continue
        sev = r["severity"]
        scope = sev.split(":")[1] if ":" in sev else "any"
        applies = branch == "all" or scope in ("any", branch)
        if not applies:
            continue
        state = "缺失" if not r["installed"] else "版本过低(%s<%s)" % (r["version"], r["need"])
        if sev.startswith("block"):
            add(blocking, "%s %s —— %s" % (r["name"], state, r["ifmiss"]))
        else:
            add(degraded, "%s %s —— %s" % (r["name"], state, r["ifmiss"]))

    bin_map = {b["name"]: b for b in bin_rows}
    if branch in ("all", "report"):
        if not bin_map["pdftotext"]["path"] and not module_ok("pymupdf"):
            add(blocking, "pdftotext 与 pymupdf 都不可用 —— 无法读 PDF 全文")
    if bin_map["soffice"]["path"]:
        if os.sep in bin_map["soffice"]["path"] and shutil.which("soffice") is None:
            add(notes, "soffice 不在 PATH，调用时必须用绝对路径: %s" % bin_map["soffice"]["path"])
    else:
        if branch in ("all", "ppt"):
            add(degraded, "LibreOffice 缺失 —— 跳过渲染目检，需在交付说明标注「未做像素级目检」")

    if branch in ("all", "ppt"):
        if raster["tag"] != TAG_OK:
            add(degraded, "Chrome/Edge 与 cairosvg 同时缺失 —— 跳过图标（不是阻塞，不许用 emoji 顶替）")

    if assets.get("error"):
        add(blocking, "路径解析失败: " + assets["error"])
    required = {"report": ("nature-paper-xray", "paper-analyzer", "academic-writing-skills"),
                "ppt": ("slide-maker",)}
    for name in (required["report"] + required["ppt"] if branch == "all" else required[branch]):
        if not (assets.get("skills") or {}).get(name):
            add(blocking, "子 skill 未解析到: %s（放同级目录或设对应环境变量）" % name)
    if branch != "ppt":
        name = "editorial-magazine"
        if not (assets.get("assets") or {}).get(name):
            add(blocking, "内置资产缺失: %s" % name)

    # poppler 来源提醒：来自 conda 时，升级/卸载 conda 会连带断链
    for b in bin_rows:
        p = (b["path"] or "").lower()
        if p and ("miniconda" in p or "anaconda" in p or "/conda/" in p or "\\conda\\" in p):
            add(notes, "%s 来自 conda（%s）—— 升级/卸载 conda 会连带断链" % (b["name"], b["path"]))
            break

    return blocking, degraded, notes


def module_ok(module):
    """小工具：判断某 python 包是否可用（verdict 里用于 pdftotext 兜底判断）。"""
    try:
        __import__(module)
        return True
    except Exception:
        return False


def main(argv=None):
    ap = argparse.ArgumentParser(description="paper-report-assistant 环境检测")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--branch", choices=["all", "report", "ppt"], default="all")
    args = ap.parse_args(argv)

    py = check_python()
    pkgs = check_packages()
    bins, raster = check_binaries()
    assets = check_assets()
    blocking, degraded, notes = verdict(pkgs, bins, raster, assets, args.branch)

    code = 2 if blocking else (1 if degraded else 0)

    result = {"python": py, "packages": pkgs, "binaries": bins, "rasterizer": raster,
              "assets": assets, "blocking": blocking, "degraded": degraded,
              "notes": notes, "exit": code, "branch": args.branch}

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return code

    W = 62
    print("=" * W)
    print("paper-report-assistant · 环境检测   (%s)" % ("全部" if args.branch == "all" else args.branch))
    print("=" * W)

    print("\n[L1 解释器]")
    flag = "✓" if py["ok"] else "✗"
    print("  %s Python %s (%d-bit, %s%s)" % (flag, py["version_full"], py["bits"], py["impl"],
                                             ", venv" if py["in_venv"] else ", conda" if py["conda"] else ""))
    print("    sys.executable : %s" % py["executable"])
    if len(py["all_on_path"]) > 1:
        print("    ! PATH 上还有: %s —— 装包请用上面这个解释器" % ", ".join(py["all_on_path"][:4]))
    if not py["ok"]:
        print("    ✗ 需要 Python ≥ 3.10")

    print("\n[L2 系统二进制]")
    for b in bins:
        icon = {"OK": "✓", "MISS": "✗", "WARN": "!"}[b["tag"]]
        ver = b["version"][:44] if b["version"] else "未检出"
        print("  %s %-10s %s" % (icon, b["name"], ver))
        if b["path"]:
            print("      %s" % b["path"])
    icon = "✓" if raster["tag"] == TAG_OK else "✗"
    names = ", ".join("%s(%s)" % (b["name"], b["path"]) for b in raster["browsers"]) or "无"
    print("  %s %-10s 浏览器: %s ; cairosvg: %s" % (icon, "SVG光栅化", names,
                                                    "有" if raster["cairosvg"] else "无"))

    print("\n[L3 Python 包]")
    for p in pkgs:
        icon = {"OK": "✓", "MISS": "✗", "WARN": "!"}[p["tag"]]
        need = ("≥" + p["need"]) if p["need"] else "任意"
        extra = "  需求 %s" % need if p["need"] else ""
        print("  %s %-18s %-10s%s" % (icon, p["name"], p["version"] or "缺失", extra))

    print("\n[L4 依赖与资产]")
    if assets.get("error"):
        print("  ✗ 路径解析失败: %s" % assets["error"])
    else:
        for name, info in (assets.get("skills") or {}).items():
            if info:
                print("  ✓ %-26s %s" % (name, info["path"]))
            else:
                print("  ✗ %-26s 未找到" % name)
        for name, info in (assets.get("assets") or {}).items():
            if info:
                print("  ✓ %-26s %s" % (name, info["path"]))
            else:
                print("  ✗ %-26s 缺失（应随本 skill 分发）" % name)

    print("\n" + "-" * W)
    if blocking:
        print("阻塞（缺失即不能跑对应分支，不许降级硬上）：")
        for t in blocking:
            print("  ✗ %s" % t)
    if degraded:
        print("降级（可跑，但必须在交付说明的「环境」一节写明）：")
        for t in degraded:
            print("  ! %s" % t)
    if notes:
        print("提示：")
        for t in notes:
            print("  · %s" % t)
    if not (blocking or degraded):
        print("✓ 环境完备，所选分支可正常运行。")

    print("-" * W)
    verdict_map = {0: "可正常运行", 1: "可运行（有降级项，须写入交付说明）", 2: "存在阻塞项"}
    print("判定: %s" % verdict_map[code])
    return code


if __name__ == "__main__":
    sys.exit(main())
