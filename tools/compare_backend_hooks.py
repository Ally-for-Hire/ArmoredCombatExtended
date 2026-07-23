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

EVIDENCE_PATTERNS = {
    "killtime_guard": re.compile(r"\bkilltime\b", re.I),
    "legacy_bullet_iteration": re.compile(r"\bpairs\s*\(\s*ACF\.Bullet\b", re.I),
    "dense_active_registry": re.compile(r"\b(?:ActiveFrame|RegisterBullet|UnregisterBullet|RemoveBullet)\b", re.I),
    "ballistics_tick_hook": re.compile(r"\b(?:ACF_OnTick|ACF_ManageBullets|ACF_Iterate_Bullets)\b", re.I),
    "network_entrypoint": re.compile(r"\b(?:net\.Start|net\.Receive|SetNW2?\w*)\b", re.I),
}
EXPIRY_PATTERN = re.compile(r"\b(?:KillTime|LifeTime)\b", re.I)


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
    expiry_lines: list[dict] = []
    evidence: list[dict] = []
    hot_file_hits: Counter[str] = Counter()
    for path, text in iter_sources(root):
        relative_path = path.relative_to(root)
        for line_no, line in enumerate(text.splitlines(), 1):
            if HOT_WORDS.search(line):
                hot_file_hits[str(path.relative_to(root)).replace("\\", "/")] += 1
            if "killtime" in line.lower():
                killtime_lines.append({"file": str(path.relative_to(root)).replace("\\", "/"), "line": line_no, "text": line.strip()[:240]})
            is_ballistics_source = "ballistic" in str(relative_path).lower() or "bullet" in str(relative_path).lower()
            is_bullet_lifetime = re.search(r"\bBullet(?:Data)?\s*\.\s*(?:KillTime|LifeTime)\b", line, re.I)
            if EXPIRY_PATTERN.search(line) and (is_ballistics_source or is_bullet_lifetime):
                expiry_lines.append({"file": str(path.relative_to(root)).replace("\\", "/"), "line": line_no, "text": line.strip()[:240]})
            for evidence_kind, pattern in EVIDENCE_PATTERNS.items():
                if pattern.search(line):
                    evidence.append({"kind": evidence_kind, "file": str(path.relative_to(root)).replace("\\", "/"), "line": line_no, "text": line.strip()[:240]})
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
        "expiry": expiry_lines,
        "hot_symbols": sorted(hot_symbols),
        "hot_files": [{"file": file, "lines": count} for file, count in hot_file_hits.most_common(25)],
        "evidence": evidence,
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


def live_ref(root: Path, ref: str, remote: str = "origin") -> str:
    try:
        line = subprocess.check_output(["git", "-C", str(root), "ls-remote", remote, ref], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(f"could not verify live upstream ref {ref}") from exc
    if not line:
        raise ValueError(f"upstream ref not found: {ref}")
    return line.split()[0]


def require_upstream_dev(root: Path, ref: str, live: str, allowed_remotes: set[str]) -> dict:
    """Fail closed unless a checkout is exactly the requested live upstream ref."""
    head = git_value(root, "rev-parse", "HEAD")
    expected = git_value(root, "rev-parse", ref)
    if head != expected:
        raise ValueError(f"checkout is {head}, not requested {ref} ({expected})")
    remote = git_value(root, "remote", "get-url", "upstream")
    normalized = remote.lower().replace("\\", "/").rstrip("/")
    if normalized not in allowed_remotes:
        raise ValueError(f"upstream remote is not an allowed ACE upstream: {remote}")
    live_head = live_ref(root, live, "upstream")
    if head != live_head:
        raise ValueError(f"checkout {head} is stale; live {live} is {live_head}")
    return {"head": head, "ref": ref, "live_ref": live, "remote": remote, "live_head": live_head}


def names(scan_result: dict, kind: str) -> set[str]:
    return {hit["name"] for hit in scan_result["hits"] if hit["kind"] == kind}


def evidence_lines(scan_result: dict, kinds: set[str], limit: int = 8) -> list[dict]:
    return [
        {"kind": item["kind"], "file": item["file"], "line": item["line"], "text": item["text"]}
        for item in scan_result["evidence"] if item["kind"] in kinds
    ][:limit]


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
    opportunities = []
    if not ace["expiry"] or not acf["expiry"]:
        opportunities.append({
            "id": "lifetime-termination-parity",
            "priority": "high",
            "claim": "Review projectile expiry in the backend that lacks an explicit lifetime marker before comparing flight cost.",
            "why": "One source inventory lacks an identifiable KillTime/LifeTime marker; this can change active-projectile residency and invalidate equal-work timing.",
            "evidence": {"ace_expiry_lines": len(ace["expiry"]), "acf3_expiry_lines": len(acf["expiry"]), "ace_killtime_lines": len(ace["killtime"]), "acf3_killtime_lines": len(acf["killtime"])},
        })
    ace_evidence = {item["kind"] for item in ace["evidence"]}
    acf_evidence = {item["kind"] for item in acf["evidence"]}
    ace_legacy = "legacy_bullet_iteration" in ace_evidence
    acf_legacy = "legacy_bullet_iteration" in acf_evidence
    ace_dense = "dense_active_registry" in ace_evidence
    acf_dense = "dense_active_registry" in acf_evidence
    if ace_legacy != acf_legacy or ace_dense != acf_dense:
        opportunities.append({
            "id": "active-set-iteration",
            "priority": "medium",
            "claim": "Profile active-bullet traversal and deletion separately from flight math.",
            "why": "The source has asymmetric active-set markers; source presence is a review lead, not a measured cost.",
            "evidence": {
                "ace_kinds": sorted(ace_evidence),
                "acf3_kinds": sorted(acf_evidence),
                "ace_lines": evidence_lines(ace, {"legacy_bullet_iteration", "dense_active_registry"}),
                "acf3_lines": evidence_lines(acf, {"legacy_bullet_iteration", "dense_active_registry"}),
            },
        })
    ace_channels = names(ace, "net_start") | names(ace, "net_receive")
    acf_channels = names(acf, "net_start") | names(acf, "net_receive")
    if ace_channels != acf_channels:
        opportunities.append({
            "id": "network-surface",
            "priority": "medium",
            "claim": "Run a connected-client replication test before making networking claims.",
            "why": "The source network-entry surface differs; server-only construction timing cannot establish receive or socket cost.",
            "evidence": {
                "ace_channels": sorted(ace_channels),
                "acf3_channels": sorted(acf_channels),
                "ace_channel_count": len(ace_channels),
                "acf3_channel_count": len(acf_channels),
            },
        })
    return {
        "schema": 1,
        "warning": "Source presence/counts are not runtime cost measurements.",
        "ace": ace,
        "acf": acf,
        "surfaces": surfaces,
        "optimization_opportunities": opportunities,
        "termination_audit": {
            "ace_killtime_hits": len(ace["killtime"]),
            "acf_killtime_hits": len(acf["killtime"]),
            "ace_expiry_hits": len(ace["expiry"]),
            "acf_expiry_hits": len(acf["expiry"]),
            "action_required": "Confirm backend-neutral expiry and zero active fixture bullets before timing.",
        },
    }


def markdown(report: dict) -> str:
    lines = ["# ACE vs ACF3 backend hook comparison", "", report["warning"], "", "| Surface | ACE | ACF3 | Shared names |", "|---|---:|---:|---:|"]
    for kind, data in report["surfaces"].items():
        lines.append(f"| `{kind}` | {data['ace_count']} | {data['acf_count']} | {len(data['shared'])} |")
    lines += ["", "## Optimization review targets", "", "These are source-backed hypotheses; validate them with profiler-off, workload-balanced runtime tests.", ""]
    for item in report["optimization_opportunities"]:
        lines.append(f"- **{item['priority']}** `{item['id']}` — {item['claim']} ({item['why']})")
    lines += ["", "## Keyword-ranked source files (review order)", ""]
    for label, tree in (("ACE", report["ace"]), ("ACF3", report["acf"])):
        top = ", ".join(f"`{item['file']}` ({item['lines']})" for item in tree["hot_files"][:10]) or "(none)"
        lines.append(f"- {label}: {top}")
    lines += ["", "## Termination audit", "", f"- ACE source lines containing `KillTime`/`LifeTime`: {report['termination_audit']['ace_expiry_hits']}", f"- ACF3 source lines containing `KillTime`/`LifeTime`: {report['termination_audit']['acf_expiry_hits']}", f"- Required gate: {report['termination_audit']['action_required']}", "", "## Backend-only surfaces", ""]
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
    parser.add_argument("--require-ace-upstream-dev", action="store_true", help="fail unless ACE is exactly the live ACE-Project-Team upstream dev ref")
    parser.add_argument("--ace-ref", default="upstream/dev", help="ACE ref required with --require-ace-upstream-dev")
    parser.add_argument("--ace-live-ref", default="refs/heads/dev", help="Live ACE ref checked with git ls-remote")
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
    ace_provenance = None
    if args.require_ace_upstream_dev:
        ace_provenance = require_upstream_dev(
            ace_root,
            args.ace_ref,
            args.ace_live_ref,
            {"https://github.com/ace-project-team/armoredcombatextended.git", "https://github.com/ace-project-team/armoredcombatextended"},
        )
    report = compare(scan(ace_root), scan(acf_root))
    report["provenance"] = {"ace_head": ace_rev, "acf_head": acf_rev, "acf_ref": args.acf_ref, "acf_live_ref": args.acf_live_ref, "acf_origin": remote, "ace_upstream": ace_provenance}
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
