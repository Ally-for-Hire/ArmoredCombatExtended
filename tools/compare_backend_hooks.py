"""Compare ACE and modern ACF3 source hook surfaces.

This is intentionally source-backed: it reports where hooks/timers/net entry points and
ballistics lifetime guards occur in each tree. It does not claim runtime cost from source counts.
Use the JSON output as a manifest for a later GProfiler/fixture run.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter
from pathlib import Path


LUA_SUFFIXES = {".lua", ".txt"}
SKIP_PARTS = {".git", "materials", "models", "sound", "particles", "resource"}

PATTERNS = {
    "hook_add": re.compile(r'\bhook\.Add\s*\(\s*(["\'])([^"\']+)\1', re.I),
    "hook_run": re.compile(r'\bhook\.Run\s*\(\s*(["\'])([^"\']+)\1', re.I),
    "timer_create": re.compile(r'\btimer\.Create\s*\(\s*(["\'])([^"\']+)\1', re.I),
    "timer_simple": re.compile(r"\btimer\.Simple\s*\("),
    "net_start": re.compile(r'\bnet\.Start\s*\(\s*(["\'])([^"\']+)\1', re.I),
    "net_receive": re.compile(r'\bnet\.Receive\s*\(\s*(["\'])([^"\']+)\1', re.I),
    "function": re.compile(r"\bfunction\s+([A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*)*)\s*\(", re.I),
    "local_function": re.compile(r"\blocal\s+function\s+([A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*)*)\s*\(", re.I),
}

HOT_WORDS = re.compile(r"ballistic|bullet|flight|damage|penetrat|spall|armor|armour|think|trace|net|timer|hook", re.I)


def iter_sources(root: Path):
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in LUA_SUFFIXES:
            continue
        if any(part in SKIP_PARTS for part in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            raise RuntimeError(f"cannot read source file: {path}")
        yield path, text


def add_hit(hits: list[dict], kind: str, name: str, path: Path, root: Path, line: int):
    rel = str(path.relative_to(root)).replace("\\", "/")
    hits.append({"kind": kind, "name": name, "file": rel, "line": line})


def scan(root: Path) -> dict:
    if not root.is_dir():
        raise ValueError(f"source root does not exist: {root}")
    hits: list[dict] = []
    killtime_lines: list[dict] = []
    for path, text in iter_sources(root):
        for line_no, line in enumerate(text.splitlines(), 1):
            if "killtime" in line.lower():
                killtime_lines.append({"file": str(path.relative_to(root)).replace("\\", "/"), "line": line_no, "text": line.strip()[:240]})
            for kind, pattern in PATTERNS.items():
                if kind == "function" and re.search(r"\blocal\s+function\b", line):
                    continue
                for match in pattern.finditer(line):
                    name = match.group(2) if kind in {"hook_add", "hook_run", "timer_create", "net_start", "net_receive"} else match.group(1) if match.lastindex else "(anonymous)"
                    add_hit(hits, kind, name, path, root, line_no)
    symbols = Counter(hit["name"] for hit in hits if hit["kind"] in {"function", "local_function"})
    hot_symbols = [name for name in symbols if HOT_WORDS.search(name)]
    by_kind: dict[str, list[dict]] = {}
    for hit in hits:
        by_kind.setdefault(hit["kind"], []).append(hit)
    return {
        "root": str(root),
        "git_revision": git_revision(root),
        "files": sum(1 for _ in iter_sources(root)),
        "hits": hits,
        "by_kind": by_kind,
        "killtime": killtime_lines,
        "hot_symbols": sorted(hot_symbols),
        "counts": dict(Counter(hit["kind"] for hit in hits)),
    }


def git_revision(root: Path) -> str | None:
    try:
        return subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def git_value(root: Path, *args: str) -> str:
    try:
        return subprocess.check_output(["git", "-C", str(root), *args], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(f"not a usable Git checkout: {root} ({' '.join(args)})") from exc


def live_ref(root: Path, ref: str) -> str:
    try:
        line = subprocess.check_output(["git", "-C", str(root), "ls-remote", "origin", ref], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(f"could not verify live upstream ref {ref}") from exc
    if not line:
        raise ValueError(f"upstream ref not found: {ref}")
    return line.split()[0]


def names(scan_result: dict, kind: str) -> set[str]:
    return {hit["name"] for hit in scan_result["hits"] if hit["kind"] == kind}


def compare(ace: dict, acf: dict) -> dict:
    kinds = sorted(set(ace["counts"]) | set(acf["counts"]))
    surfaces = {}
    for kind in kinds:
        left, right = names(ace, kind), names(acf, kind)
        surfaces[kind] = {
            "ace_only": sorted(left - right),
            "acf_only": sorted(right - left),
            "shared": sorted(left & right),
            "ace_count": sum(1 for hit in ace["hits"] if hit["kind"] == kind),
            "acf_count": sum(1 for hit in acf["hits"] if hit["kind"] == kind),
        }
    return {
        "schema": 1,
        "warning": "Source presence/counts are not runtime cost measurements.",
        "ace": ace,
        "acf": acf,
        "surfaces": surfaces,
        "termination_audit": {
            "ace_killtime_hits": len(ace["killtime"]),
            "acf_killtime_hits": len(acf["killtime"]),
            "action_required": "Confirm backend-neutral expiry and zero active fixture bullets before timing.",
        },
    }


def markdown(report: dict) -> str:
    lines = ["# ACE vs ACF3 backend hook comparison", "", report["warning"], "", "| Surface | ACE | ACF3 | Shared names |", "|---|---:|---:|---:|"]
    for kind, data in report["surfaces"].items():
        lines.append(f"| `{kind}` | {data['ace_count']} | {data['acf_count']} | {len(data['shared'])} |")
    lines += ["", "## Termination audit", "", f"- ACE source lines containing `KillTime`: {report['termination_audit']['ace_killtime_hits']}", f"- ACF3 source lines containing `KillTime`: {report['termination_audit']['acf_killtime_hits']}", f"- Required gate: {report['termination_audit']['action_required']}", "", "## Backend-only surfaces", ""]
    for kind, data in report["surfaces"].items():
        if data["ace_only"] or data["acf_only"]:
            lines.append(f"### `{kind}`")
            if data["ace_only"]:
                values = data["ace_only"]
                if kind in {"function", "local_function"}:
                    values = [x for x in values if HOT_WORDS.search(x)]
                lines.append("- ACE-only: " + ", ".join(f"`{x}`" for x in values[:40]) + (" …" if len(values) > 40 else ""))
            if data["acf_only"]:
                values = data["acf_only"]
                if kind in {"function", "local_function"}:
                    values = [x for x in values if HOT_WORDS.search(x)]
                lines.append("- ACF3-only: " + ", ".join(f"`{x}`" for x in values[:40]) + (" …" if len(values) > 40 else ""))
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ace", type=Path, required=True)
    parser.add_argument("--acf", type=Path, required=True)
    parser.add_argument("--acf-ref", default="origin/dev", help="Git ref that must resolve to the scanned ACF tree")
    parser.add_argument("--acf-live-ref", default="refs/heads/dev", help="Live upstream ref checked with git ls-remote")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    ace_root, acf_root = args.ace.resolve(), args.acf.resolve()
    ace_rev = git_value(ace_root, "rev-parse", "HEAD")
    acf_rev = git_value(acf_root, "rev-parse", "HEAD")
    expected_acf = git_value(acf_root, "rev-parse", args.acf_ref)
    if acf_rev != expected_acf:
        raise SystemExit(f"ACF checkout is {acf_rev}, not requested {args.acf_ref} ({expected_acf})")
    remote = git_value(acf_root, "remote", "get-url", "origin")
    normalized_remote = remote.lower().replace("\\", "/").rstrip("/")
    allowed_remotes = {"https://github.com/acf-team/acf-3.git", "http://github.com/acf-team/acf-3.git", "git@github.com:acf-team/acf-3.git", "ssh://git@github.com/acf-team/acf-3.git"}
    if normalized_remote not in allowed_remotes:
        raise SystemExit(f"ACF origin is not the upstream ACF-Team/ACF-3 repository: {remote}")
    live_acf = live_ref(acf_root, args.acf_live_ref)
    if acf_rev != live_acf:
        raise SystemExit(f"ACF checkout {acf_rev} is stale; live {args.acf_live_ref} is {live_acf}")
    report = compare(scan(ace_root), scan(acf_root))
    report["provenance"] = {"ace_head": ace_rev, "acf_head": acf_rev, "acf_ref": args.acf_ref, "acf_live_ref": args.acf_live_ref, "acf_origin": remote}
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(markdown(report), encoding="utf-8")
    if not args.json and not args.markdown:
        print(markdown(report), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
