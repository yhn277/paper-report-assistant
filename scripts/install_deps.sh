#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# install_deps.sh — 缺失依赖自动安装（bash / Git Bash / WSL / macOS / Linux）
#
#   ./install_deps.sh                 # 只装缺失的 Python 包（核心），并打印系统依赖指引
#   ./install_deps.sh --with-optional # 连可选包（python-docx / cairosvg）一起尝试
#   ./install_deps.sh --conda         # 用 conda 装 poppler 等系统依赖
#   ./install_deps.sh --dry-run       # 只打印将要执行的命令
#   PRA_PYTHON=/path/to/python ./install_deps.sh   # 指定解释器
#
# 铁律：只装 requirements 里列的包。skia-pathops / uharfbuzz / edge-tts 属于别的
# PPT skill，对本项目无用且在 py3.13-win 上没有轮子，装它只会失败，不要装。
# ---------------------------------------------------------------------------
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_ROOT="$(cd "$HERE/.." && pwd)"
PY="${PRA_PYTHON:-}"

CORE_PKGS=(python-pptx pymupdf Pillow matplotlib numpy PyYAML markdown openpyxl)
OPT_PKGS=(python-docx cairosvg)
WITH_OPT=0
USE_CONDA=0
DRY=0

for arg in "$@"; do
  case "$arg" in
    --with-optional) WITH_OPT=1 ;;
    --conda)         USE_CONDA=1 ;;
    --dry-run)       DRY=1 ;;
    -h|--help)       sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "未知参数: $arg"; exit 64 ;;
  esac
done

if [ -z "$PY" ]; then
  for c in python3 python; do
    if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
  done
fi
if [ -z "$PY" ]; then
  echo "✗ 找不到 Python。请先安装 Python ≥ 3.10，或用 PRA_PYTHON 指定解释器。"
  exit 2
fi

run() {
  if [ "$DRY" = "1" ]; then echo "  [dry-run] $*"; else echo "  \$ $*"; "$@"; fi
}

echo "解释器: $PY"
"$PY" -c 'import sys;print("版本 :",sys.version.split()[0]);print("路径 :",sys.executable)'

MISSING_JSON="$("$PY" "$HERE/env_check.py" --json 2>/dev/null)"
missing_pkgs() {
  printf '%s' "$MISSING_JSON" | "$PY" -c '
import json,sys
d=json.load(sys.stdin)
want=set(sys.argv[1].split())
for p in d["packages"]:
    if (p["name"] in want or p["module"] in want) and p["tag"]!="OK":
        print(p["name"] if p["name"] in want else p["module"])
' "$1" | tr '\n' ' '
}

echo ""
echo "== 1) Python 包 =="
CORE_MISS="$(missing_pkgs "${CORE_PKGS[*]}")"
if [ -z "${CORE_MISS// /}" ]; then
  echo "  ✓ 核心包齐备"
else
  echo "  缺失: $CORE_MISS"
  # shellcheck disable=SC2086
  run "$PY" -m pip install --upgrade $CORE_MISS
fi

if [ "$WITH_OPT" = "1" ]; then
  OPT_MISS="$(missing_pkgs "${OPT_PKGS[*]}")"
  if [ -n "${OPT_MISS// /}" ]; then
    echo "  可选包缺失: $OPT_MISS （装失败不影响主链路）"
    # shellcheck disable=SC2086
    run "$PY" -m pip install $OPT_MISS || echo "  ! 可选包安装失败，已跳过"
  else
    echo "  ✓ 可选包齐备"
  fi
fi

echo ""
echo "== 2) 系统依赖 =="
# 与 env_check.py 用同一份实况，避免两套探测逻辑给出互相矛盾的结论
EVAL="$("$PY" -c '
import json,sys
d=json.loads(sys.argv[1])
bins={b["name"]:b["path"] for b in d["binaries"]}
print("P_NEED=%d" % (0 if bins.get("pdftotext") else 1))
print("P_PATH=\"%s\"" % (bins.get("pdftotext") or ""))
print("S_NEED=%d" % (0 if bins.get("soffice") else 1))
print("S_PATH=\"%s\"" % (bins.get("soffice") or ""))
print("R_NEED=%d" % (0 if d["rasterizer"]["tag"]=="OK" else 1))
' "$MISSING_JSON" 2>/dev/null)"
if [ -n "$EVAL" ]; then eval "$EVAL"; else P_NEED=1; S_NEED=1; R_NEED=1; P_PATH=""; S_PATH=""; fi

if [ "$P_NEED" = "1" ]; then
  echo "  ✗ poppler（pdftotext/pdftoppm/pdfimages）缺失。三选一："
  if [ "$USE_CONDA" = "1" ]; then
    run conda install -y -c conda-forge poppler
  else
    echo "     conda : conda install -y -c conda-forge poppler"
    echo "     mac   : brew install poppler"
    echo "     deb   : sudo apt-get update && sudo apt-get install -y poppler-utils"
  fi
else
  echo "  ✓ poppler 就绪（$P_PATH）"
fi

if [ "$S_NEED" = "1" ]; then
  echo "  ! LibreOffice 未检出。缺它会跳过渲染目检（降级，不阻塞）。"
  echo "     win   : winget install --id TheDocumentFoundation.LibreOffice"
  echo "     mac   : brew install --cask libreoffice"
  echo "     deb   : sudo apt-get install -y libreoffice"
elif [ -n "$S_PATH" ]; then
  if command -v soffice >/dev/null 2>&1; then
    echo "  ✓ LibreOffice 就绪（$S_PATH）"
  else
    echo "  ✓ LibreOffice 就绪，但不在 PATH —— 调用时必须用绝对路径: $S_PATH"
  fi
fi

if [ "$R_NEED" = "1" ]; then
  echo "  ! 缺 SVG 光栅化器（Chrome/Edge/cairosvg 三者皆无）→ 图标会失败。"
  echo "     装 Chrome/Edge，或 ./install_deps.sh --with-optional（尝试 cairosvg）。"
else
  echo "  ✓ SVG 光栅化器可用"
fi

echo ""
echo "== 3) 路径与资产 =="
"$PY" "$HERE/resolve_paths.py" || echo "  ! 有子 skill 未解析到，见上。"

echo ""
echo "== 4) 复检 =="
"$PY" "$HERE/env_check.py"
code=$?
echo ""
case $code in
  0) echo "✓ 安装完成，环境完备。" ;;
  1) echo "✓ 主链路可跑，仍有降级项（须写进交付说明的「环境」一节）。" ;;
  2) echo "✗ 仍有阻塞项，按上面的提示补齐后再跑。" ;;
esac
exit $code
