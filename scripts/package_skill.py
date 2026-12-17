#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""package_skill.py — 上架前的打包门禁：校验 frontmatter 与目录层级，然后出 zip。

踩过的坑（按顺序被平台打回过）：
  1) SKILL.md 藏在子目录里 —— 平台要求 zip 根直接看到 SKILL.md，多套一层文件夹会报「缺少 SKILL.md」
  2) frontmatter 缺 version / display_name / display_name_en / description_zh / description_en / author
     —— 平台只读顶层字段；源码里的 metadata: 嵌套会被忽略，出包时这里统一展开到顶层
  3) 目录层级超限 —— 只允许「根目录 / 一级目录 / 文件」；三级目录直接解析失败
  4) name 必须是 kebab-case 纯 ASCII，且与目录名一致
  5) version 必须是三段式语义化版本（1.0.0），写 1.1 会报错
  6) examples_zh / examples_en 最多 3 条，超出直接解析失败
  7) 值里出现半角「冒号+空格」会被当成嵌套键；出包时所有文本值统一加双引号，示例用单行流式列表

用法：
  python scripts/package_skill.py                     # 校验 + 出 zip（默认写到上一级目录，SKILL.md 在包根）
  python scripts/package_skill.py --check-only        # 只校验，不打包
  python scripts/package_skill.py --out D:/x.zip      # 指定输出
  python scripts/package_skill.py --with-folder       # 仅调试：多包一层同名文件夹（开放平台不要用）

退出码：0 校验通过（并已出包）；1 有硬问题。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

# 开放平台 frontmatter 必填八项（顺序即出包时的书写顺序）
REQUIRED = [
    ("name", "Skill 标识名（kebab-case，须与目录名一致）"),
    ("display_name", "Skill 中文展示名"),
    ("display_name_en", "Skill 英文展示名"),
    ("description", "一句话描述技能能力与触发词"),
    ("description_zh", "Skill 中文描述"),
    ("description_en", "Skill 英文描述"),
    ("version", "Skill 版本号（三段式语义化，如 1.0.0）"),
    ("author", "作者 / 合作方名称"),
]
EXAMPLES = ("examples_zh", "examples_en")
MAX_EXAMPLES = 3
KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?$")
# 单行值里出现第二个「半角冒号+空格」会被 YAML 当成嵌套键
RISKY = re.compile(r"^[ \t]*[A-Za-z_]+:[ \t]+.*:[ \t]", re.M)

SKIP_DIRS = {".git", "__pycache__", ".idea", ".vscode", ".pytest_cache", "tests"}
SKIP_FILES = {".DS_Store", "Thumbs.db", ".gitignore"}
# 固定时间戳，保证同一份源码每次打出的 zip 字节一致
ZIP_DATE = (2026, 1, 1, 0, 0, 0)


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _fallback_parse(fm: str) -> dict:
    """没装 PyYAML 时的兜底解析：支持顶层键值、metadata 嵌套块与 - 列表。"""
    data, meta = {}, {}
    in_meta, list_key = False, None
    for raw in fm.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indented = raw[:1] in (" ", "\t")
        line = raw.strip()
        if not indented:
            in_meta, list_key = False, None
            if ":" not in line:
                continue
            key, val = line.split(":", 1)
            key, val = key.strip(), val.strip()
            if key == "metadata" and not val:
                in_meta = True
            elif val:
                data[key] = _unquote(val)
        elif in_meta:
            if line.startswith("- ") and list_key:
                meta.setdefault(list_key, []).append(_unquote(line[2:]))
            elif ":" in line:
                key, val = line.split(":", 1)
                key, val = key.strip(), val.strip()
                if val:
                    meta[key], list_key = _unquote(val), None
                else:
                    meta[key], list_key = [], key
    return {**meta, **data}


def read_frontmatter_from_text(txt: str):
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
        data = _fallback_parse(fm)
    except Exception as e:
        return None, txt, "YAML 解析失败：%s" % e
    if not isinstance(data, dict):
        return None, txt, "frontmatter 不是映射结构"
    metadata = data.get("metadata") or {}
    if not isinstance(metadata, dict):
        return None, txt, "metadata 必须为映射"
    return {**metadata, **data}, txt, None


def read_frontmatter(path: Path):
    return read_frontmatter_from_text(path.read_text(encoding="utf-8"))


def collect_files():
    files = []
    for p in sorted(ROOT.rglob("*")):
        rel = p.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if p.is_file() and p.name in SKIP_FILES:
            continue
        if p.is_file() and not p.is_symlink() and (
            rel.as_posix() in {"SKILL.md", "README.md", "paths.yaml"} or
            len(rel.parts) >= 2 and rel.parts[0] in {"scripts","references","prompts","templates"}
            and p.suffix in {".md",".py",".ps1",".sh",".html"}):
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
        checks.append((key, ("OK：%s" % (str(val)[:46].replace("\n", " ") if ok else "缺失"))))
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

    for key in EXAMPLES:
        val = data.get(key)
        if val is None:
            continue
        if not isinstance(val, (list, tuple)):
            problems.append((key, "必须是列表，例如 [\"案例一\", \"案例二\"]"))
            continue
        if not 1 <= len(val) <= MAX_EXAMPLES:
            problems.append((key, "最多 %d 条，当前 %d 条（超出平台会解析失败）" % (MAX_EXAMPLES, len(val))))
        elif not all(isinstance(x, str) and x.strip() for x in val):
            problems.append((key, "每条都必须是非空字符串"))
        else:
            checks.append((key, "OK：%d 条" % len(val)))

    for key, val in data.items():
        if key == "metadata":
            continue
        if isinstance(val, str) and ("\n" in val or "\r" in val):
            problems.append((key, "不能包含换行；长描述请写成单行"))

    if RISKY.search(fm_path.read_text(encoding="utf-8").split("\n---")[0]):
        warnings.append("frontmatter 里有「半角冒号+空格」的行；出包时会自动加双引号，源码里建议改成全角冒号")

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


def render_platform_skill_md(txt: str, data: dict) -> str:
    """把源码 frontmatter 展开成平台可解析的顶层字段。

    - 字段顺序固定：name → display_name → display_name_en → description →
      description_zh → description_en → examples_zh → examples_en → version → author
    - name / version 保持裸值，其余文本统一双引号包裹（防「冒号+空格」把 YAML 拆成嵌套键）
    - examples 用单行流式列表 ["a", "b", "c"]
    """
    head, body = txt.split("\n---", 1)

    def q(key: str) -> str:
        return json.dumps(str(data.get(key, "")).strip(), ensure_ascii=False)

    lines = ["---", "name: %s" % str(data["name"]).strip()]
    for key in ("display_name", "display_name_en", "description", "description_zh", "description_en"):
        lines.append("%s: %s" % (key, q(key)))
    for key in EXAMPLES:
        items = data.get(key) or []
        if items:
            lines.append("%s: %s" % (key, json.dumps([str(x).strip() for x in items], ensure_ascii=False)))
    lines.append("version: %s" % str(data["version"]).strip())
    lines.append("author: %s" % q("author"))
    lines.append("---")
    return "\n".join(lines) + body


def build(out: Path, with_folder: bool = False):
    files = collect_files()
    prefix = (ROOT.name + "/") if with_folder else ""
    data, txt, err = read_frontmatter(ROOT / "SKILL.md")
    if err:
        raise SystemExit("frontmatter 解析失败：%s" % err)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        ordered = sorted(files, key=lambda f: (f.as_posix() != "SKILL.md", f.as_posix()))
        for rel in ordered:
            info = zipfile.ZipInfo(prefix + rel.as_posix(), date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            if rel.as_posix() == "SKILL.md":
                payload = render_platform_skill_md(txt, data).encode("utf-8")
            else:
                payload = (ROOT / rel).read_bytes().replace(b"\r\n", b"\n")
            z.writestr(info, payload)
    return len(files)


def main(argv=None):
    ap = argparse.ArgumentParser(description="上架前校验 + 打包（WorkBuddy 开放平台）")
    ap.add_argument("--out", default=None,
                    help="输出路径，默认 ../<name>-platform-<version>.zip")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--with-folder", action="store_true",
                    help="仅调试用：zip 内多包一层同名文件夹（开放平台要求 SKILL.md 在包根）")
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

    data, _, _ = read_frontmatter(ROOT / "SKILL.md")
    out = Path(args.out) if args.out else ROOT.parent / ("%s-platform-%s.zip" % (ROOT.name, data["version"]))
    n = build(out, args.with_folder)
    size = out.stat().st_size / 1024
    layout = ("外层包一层 %s/（仅调试）" % ROOT.name) if args.with_folder else "包根直接是 SKILL.md（开放平台要求）"
    print("\n✓ 已出包：%s" % out)
    print("  文件 %d 个 · %.1f KB · 布局：%s" % (n, size, layout))
    print("  frontmatter 已展开到顶层：8 项必填 + 示例流式列表 + 文本加双引号")
    return 0


if __name__ == "__main__":
    sys.exit(main())
