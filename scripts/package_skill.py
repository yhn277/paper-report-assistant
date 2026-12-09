#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""package_skill.py — 上架前的打包门禁：校验 frontmatter 与目录层级，然后出 zip。

踩过的坑（按顺序被平台打回过）：
  1) 目录层级超限 —— 只允许「根目录 / 一级目录 / 文件」；三级目录直接解析失败
  2) frontmatter 缺 display_name / display_name_en / description_zh / description_en
  3) frontmatter 缺 version
  4) name 必须是 kebab-case 纯 ASCII，且与目录名一致

用法：
  python scripts/package_skill.py                     # 校验 + 出 zip（默认写到上一级目录）
  python scripts/package_skill.py --check-only        # 只校验，不打包
  python scripts/package_skill.py --out D:/x.zip      # 指定输出
  python scripts/package_skill.py --with-folder       # 多包一层同名文件夹（有些平台要这个形态）

退出码：0 校验通过（并已出包）；1 有硬问题。
"""

from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

REQUIRED = [
    ("name", "Skill 标识名（kebab-case，须与目录名一致）"),
    ("display_name", "Skill 中文展示名"),
    ("display_name_en", "Skill 英文展示名"),
    ("description_zh", "Skill 中文描述"),
    ("description_en", "Skill 英文描述"),
    ("version", "Skill 版本号（语义化，如 1.0.0）"),
]
KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?$")

SKIP_DIRS = {".git", "__pycache__", ".idea", ".vscode", ".pytest_cache"}
SKIP_FILES = {".DS_Store", "Thumbs.db", ".gitignore"}

# frontmatter 里单行值出现「半角冒号+空格」或未转义引号会导致 YAML 解析失败，这里顺手体检
RISKY = re.compile(r"^[A-Za-z_]+:\s+.*:\s", re.M)


def read_frontmatter(path: Path):
    txt = path.read_text(encoding="utf-8")
    if not txt.startswith("---"):
        return None, txt, "SKILL.md 不是以 --- 开头（没有 frontmatter）"
    parts = txt.split("\n---", 1)
    if len(parts) < 2:
        return None, txt, "frontmatter 没有闭合的 ---"
    fm = parts[0][3:]
    try:
        import yaml
        data = yaml.safe_load(fm)
    except ImportError:
        data = {}
        for line in fm.splitlines():
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$", line)
            if m and m.group(2) and not m.group(2).startswith(">"):
                data[m.group(1)] = m.group(2).strip()
    except Exception as e:
        return None, txt, "YAML 解析失败：%s" % e
    if not isinstance(data, dict):
        return None, txt, "frontmatter 不是映射结构"
    return data, txt, None


def collect_files():
    files = []
    for p in sorted(ROOT.rglob("*")):
        rel = p.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if p.is_file() and p.name in SKIP_FILES:
            continue
        if p.is_file():
            files.append(rel)
    return files


def check():
    problems, warnings = [], []
    fm_path = ROOT / "SKILL.md"
    checks = []

    if not fm_path.exists():
        return [("SKILL.md", "根目录没有 SKILL.md")], [], []

    data, body, err = read_frontmatter(fm_path)
    if err:
        return [("frontmatter", err)], [], []
    checks.append(("SKILL.md 位置", "根目录，OK"))

    for key, desc in REQUIRED:
        val = data.get(key)
        ok = bool(str(val).strip()) if val is not None else False
        checks.append((key, ("OK：%s" % (str(val)[:46].replace("\n", " ") if ok else "缺失"))) )
        if not ok:
            problems.append((key, "缺少 %s" % desc))

    name = str(data.get("name") or "")
    if name:
        if not KEBAB.match(name):
            problems.append(("name 格式", "必须是 kebab-case 纯 ASCII：%r" % name))
        elif name != ROOT.name:
            problems.append(("name 与目录名", "frontmatter=%r / 目录=%r，两者必须一致（平台会校验）"
                             % (name, ROOT.name)))
        else:
            checks.append(("name↔目录名", "一致：%s" % name))

    ver = str(data.get("version") or "")
    if ver and not SEMVER.match(ver):
        problems.append(("version 格式", "应为 1.0.0 形式，当前 %r" % ver))

    if RISKY.search(fm_path.read_text(encoding="utf-8").split("\n---")[0]):
        warnings.append("frontmatter 里有「半角冒号+空格」的行，YAML 可能被解析成新键；长描述请用 >- 折叠块")

    files = collect_files()
    over = [str(f) for f in files if len(f.parts) > 2]
    checks.append(("目录层级", "最深 %d 级（根/一级/文件）" % max([len(f.parts) for f in files] or [1])))
    if over:
        problems.append(("目录层级", "以下文件超过两级，平台会解析失败：%s" % ", ".join(over[:6])))

    subdirs = sorted({f.parts[0] for f in files if len(f.parts) > 1})
    checks.append(("一级目录", ", ".join(subdirs) or "无"))

    if not files:
        problems.append(("打包", "没有可打包的文件"))
    if len(body) < 800:
        warnings.append("SKILL.md 正文偏短（%d 字符），平台审核可能认为说明不足" % len(body))

    return problems, warnings, checks


def build(out: Path, with_folder: bool):
    files = collect_files()
    prefix = (ROOT.name + "/") if with_folder else ""
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel in files:
            z.write(ROOT / rel, prefix + rel.as_posix())
    return len(files)


def main(argv=None):
    ap = argparse.ArgumentParser(description="上架前校验 + 打包")
    ap.add_argument("--out", default=str(ROOT.parent / (ROOT.name + ".zip")))
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--with-folder", action="store_true",
                    help="zip 内多包一层同名文件夹（默认 SKILL.md 在包根）")
    args = ap.parse_args(argv)

    problems, warnings, checks = check()

    print("上架前校验 · %s" % ROOT.name)
    for k, v in checks:
        print("  ✓ %-18s %s" % (k, v))
    if warnings:
        print("")
        for w in warnings:
            print("  ! %s" % w)
    if problems:
        print("")
        for k, v in problems:
            print("  ✗ %-18s %s" % (k, v))
        print("\n✗ 有 %d 处硬问题，未打包。" % len(problems))
        return 1

    if args.check_only:
        print("\n✓ 校验通过（未打包）。")
        return 0

    n = build(Path(args.out), args.with_folder)
    size = Path(args.out).stat().st_size / 1024
    layout = "根/一级/文件（SKILL.md 在包根）" if not args.with_folder else "外层包一层 %s/" % ROOT.name
    print("\n✓ 已出包：%s" % args.out)
    print("  文件 %d 个 · %.1f KB · 布局：%s" % (n, size, layout))
    return 0


if __name__ == "__main__":
    sys.exit(main())
