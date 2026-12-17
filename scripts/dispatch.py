"""Prepare independent jobs and one page-indexed source. No installs or generation."""
import argparse
import hashlib
import json
from pathlib import Path

import env_check as env
from figure_diff import candidate_pages, collect_captions, read_pages


def jobs(branch, packages, binaries, raster, assets):
    for name in (("report", "ppt") if branch == "both" else (branch,)):
        blocked, degraded, notes = env.verdict(packages, binaries, raster, assets, name)
        yield dict(branch=name, status=2 if blocked else int(bool(degraded)),
                   blocking=blocked, degraded=degraded, notes=notes,
                   guide=f"references/{name}-branch.md",
                   prompt="prompts/" + ("report-prompt.md" if name == "report"
                                        else "ppt-prompt-pack.md"))


def fingerprint(pdf):
    digest = hashlib.sha256()
    with pdf.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--branch", choices=("both", "report", "ppt"), required=True)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    root = args.work
    if not args.pdf.is_file():
        parser.error("PDF not found")
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        parser.error("Choose a new or empty run directory to avoid mixing papers")
    pages, reader = read_pages(args.pdf.resolve())
    if not any(t.strip() for _, t in pages):
        parser.error("No readable text. Check PDF or use OCR.")
    bins, raster = env.check_binaries()
    assets = env.check_assets()
    tasks = list(jobs(args.branch, env.check_packages(), bins, raster, assets))
    result = dict(source=args.pdf.name, sha256=fingerprint(args.pdf),
                  pages=len(pages), reader=reader, captions=collect_captions(pages),
                  empty_pages=[i for i, t in pages if not t.strip()],
                  jobs=tasks, skills=assets.get("skills", {}))
    result["candidate_pages"] = candidate_pages(args.pdf, result["captions"])
    if not result["captions"] or result["empty_pages"]:
        for job in tasks:
            job["degraded"].append("Check pages and captions visually before delivery")
            job["status"] = max(1, job["status"])
    root.mkdir(parents=True, exist_ok=True)
    (root / "source.txt").write_text(
        "\n".join(f"\n=== PDF {i} ===\n{t}" for i, t in pages), encoding="utf8")
    (root / "plan.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    print(root / "plan.json", [(j["branch"], j["status"]) for j in tasks])
    return max(j["status"] for j in tasks)


if __name__ == "__main__":
    raise SystemExit(main())
