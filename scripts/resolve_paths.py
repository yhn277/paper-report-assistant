#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""resolve_paths.py — 按 paths.yaml 解析 4 个子 skill 与自有资产的实际位置。

三级解析，命中即停：
  1) 环境变量（PRA_ACADEMIC_WRITING_SKILLS / PRA_NATURE_PAPER_XRAY / ...）
  2) 自动探测（search_roots × candidates，且 markers 全部存在）
  3) fallback（本机兜底绝对路径）

用法：
  python resolve_paths.py                 # 人读报告
  python resolve_paths.py --json          # 机器读（供 env_check.py / 上层调度消费）
  python resolve_paths.py --write-json resolved.json
  python resolve_paths.py --root D:/skills/other --root .   # 追加搜索根
  python resolve_paths.py --parser builtin                  # 强制内置解析器（无 PyYAML 时的实测）

退出码：0 全部解析成功；1 有必需项未命中。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
DEFAULT_YAML = SKILL_ROOT / "paths.yaml"


# --------------------------------------------------------------------------
# 简易 YAML 解析（只覆盖本文件所用子集：嵌套映射、标量列表、> 折叠块、注释）
# 目的是让本脚本在没有 PyYAML 的机器上也能跑——paths.yaml 必须永远可读。
# --------------------------------------------------------------------------
def _strip_comment(line: str) -> str:
    if line.lstrip().startswith("#"):
        return ""
    idx = line.find(" #")
    if idx != -1:
        line = line[:idx]
    return line.rstrip()


def _scalar(text: str):
    t = text.strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in ("'", '"'):
        return t[1:-1]
    low = t.lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("null", "~", ""):
        return None
    if re.fullmatch(r"-?\d+", t):
        return int(t)
    return t


def _parse_block(lines, i, indent):
    node = None
    while i < len(lines):
        ind, content = lines[i]
        if ind < indent:
            break
        if content.startswith("- "):
            if node is None:
                node = []
            if not isinstance(node, list):
                break
            node.append(_scalar(content[2:]))
            i += 1
            continue
        if ":" not in content:
            i += 1
            continue
        if node is None:
            node = {}
        if not isinstance(node, dict):
            break
        key, _, val = content.partition(":")
        key, val = key.strip(), val.strip()
        i += 1
        if val in (">", "|", ">-", "|-"):
            buf = []
            while i < len(lines) and lines[i][0] > ind:
                buf.append(lines[i][1])
                i += 1
            node[key] = " ".join(buf) if val.startswith(">") else "\n".join(buf)
        elif val == "":
            if i < len(lines) and lines[i][0] > ind:
                child, i = _parse_block(lines, i, lines[i][0])
                node[key] = child
            else:
                node[key] = None
        else:
            node[key] = _scalar(val)
    return node, i


def parse_simple_yaml(text: str):
    lines = []
    for raw in text.splitlines():
        s = _strip_comment(raw)
        if not s.strip():
            continue
        lines.append((len(s) - len(s.lstrip(" ")), s.strip()))
    if not lines:
        return {}
    node, _ = _parse_block(lines, 0, lines[0][0])
    return node


def load_yaml(path: Path):
    text = path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore
        return yaml.safe_load(text), "PyYAML"
    except Exception:
        return parse_simple_yaml(text), "builtin"


# --------------------------------------------------------------------------
# 变量展开：支持 ${VAR} / ${VAR:-默认值} / ~
# --------------------------------------------------------------------------
_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def expand(text: str, env=None):
    env = os.environ if env is None else env
    if not isinstance(text, str):
        return text
    for _ in range(3):  # 处理嵌套默认值
        def repl(m):
            name, default = m.group(1), m.group(2)
            val = env.get(name)
            if val:
                return val
            return default if default is not None else m.group(0)
        new = _ENV_RE.sub(repl, text)
        if new == text:
            break
        text = new
    if "${" in text:  # 仍有未展开变量 → 整条作废
        return None
    return str(Path(os.path.expanduser(text))) if text.startswith("~") else text


def has_markers(path: Path, markers):
    if not markers:
        return path.is_dir()
    return all((path / m).exists() for m in markers)


def resolve(yaml_path: Path, extra_roots=None, parser="auto", env=None):
    if parser == "builtin":
        data = parse_simple_yaml(yaml_path.read_text(encoding="utf-8"))
        engine = "builtin"
    else:
        data, engine = load_yaml(yaml_path)

    data = data or {}
    env = os.environ if env is None else env

    roots, rejected = [], []
    for r in data.get("search_roots") or []:
        val = expand(r, env)
        if not val:
            rejected.append({"candidate": r, "why": "环境变量未设置，跳过该搜索根"})
            continue
        p = Path(val)
        if not p.is_absolute():
            p = (SKILL_ROOT / p)
        p = Path(os.path.normpath(str(p)))
        if p.is_dir():
            roots.append(p)
        else:
            rejected.append({"candidate": str(p), "why": "搜索根不存在"})
    for r in extra_roots or []:
        p = Path(os.path.normpath(str(Path(r).absolute())))
        if p.is_dir():
            roots.append(p)

    out = {"skill_root": str(SKILL_ROOT), "yaml": str(yaml_path),
           "engine": engine, "roots": [str(r) for r in roots],
           "skills": {}, "assets": {}, "missing": [], "rejected": rejected}

    def do_block(block, bucket, required_default=True):
        for name, spec in (block or {}).items():
            spec = spec or {}
            found, how = None, None

            env_name = spec.get("env")
            if env_name:
                raw = expand("${%s}" % env_name, env)
                if raw:
                    cand = Path(os.path.normpath(raw))
                    if has_markers(cand, spec.get("markers")):
                        found, how = cand, "env:%s" % env_name
                    else:
                        rejected.append({"candidate": str(cand),
                                         "why": "%s 已设置但 markers 不命中，继续探测" % env_name})

            if not found and not spec.get("path"):
                for root in roots:
                    for c in spec.get("candidates") or []:
                        cand = Path(os.path.normpath(str(root / c)))
                        if has_markers(cand, spec.get("markers")):
                            found, how = cand, "detect:%s/%s" % (root, c)
                            break
                    if found:
                        break

            if not found:
                for c in spec.get("fallback") or []:
                    cand = Path(os.path.normpath(expand(c, env) or c))
                    if has_markers(cand, spec.get("markers")):
                        found, how = cand, "fallback:%s" % c
                        break

            if not found and spec.get("path"):  # 自有资产：相对本 skill 根
                cand = (SKILL_ROOT / spec["path"]).resolve()
                if has_markers(cand, spec.get("markers")):
                    found, how = cand, "local"

            if found:
                bucket[name] = {"path": str(found), "how": how,
                                "role": (spec.get("role") or "").strip()}
            else:
                bucket[name] = None
                if spec.get("required", required_default):
                    out["missing"].append(name)

    do_block(data.get("skills"), out["skills"])
    do_block(data.get("assets"), out["assets"])

    out["ok"] = not out["missing"]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="解析 paper-report-assistant 的子 skill 路径")
    ap.add_argument("--yaml-file", default=str(DEFAULT_YAML))
    ap.add_argument("--root", action="append", default=[], help="追加搜索根（可多次）")
    ap.add_argument("--json", action="store_true", help="只输出 JSON")
    ap.add_argument("--write-json", metavar="PATH")
    ap.add_argument("--parser", choices=["auto", "builtin"], default="auto")
    args = ap.parse_args(argv)

    res = resolve(Path(args.yaml_file), args.root, args.parser)

    if args.write_json:
        Path(args.write_json).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print("paper-report-assistant · 依赖路径解析")
        print("  解析器 : %s   本 skill 根: %s" % (res["engine"], res["skill_root"]))
        print("  搜索根 : %s" % (", ".join(res["roots"]) or "（无）"))
        print("")
        rows = [("skills", res["skills"]), ("assets", res["assets"])]
        for label, bucket in rows:
            if not bucket:
                continue
            print("  [%s]" % label)
            for name, info in bucket.items():
                if info:
                    how = info["how"]
                    tag = {"env": "环境变量", "detect": "自动探测", "fallback": "兜底", "local": "内置"}[how.split(":")[0]]
                    print("    ✓ %-26s %s  (%s)" % (name, info["path"], tag))
                else:
                    print("    ✗ %-26s 未找到" % name)
            print("")
        if res["missing"]:
            print("  ✗ 缺失: %s" % ", ".join(res["missing"]))
            print("    → 把对应子 skill 放到本 skill 同级目录，或设置 paths.yaml 里对应的环境变量。")
        else:
            print("  ✓ 全部解析成功")
        notable = [r for r in res["rejected"] if "markers" in r["why"]]
        if notable:
            print("  ! 注意: 有同名目录因判据不全被排除（多半是残缺副本）:")
            for r in notable:
                print("      - %s" % r["candidate"])

    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
