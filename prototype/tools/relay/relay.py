#!/usr/bin/env python3
"""SpecRelay add-on for OpenSpec (stdlib only). PROTOTYPE - see design doc §14 for known
cross-platform issues (fnmatch case, git -z, console encoding) to fix in the real implementation.

OpenSpec owns: specs (current truth), changes, deltas, archive, artifact workflow.
This add-on adds only what OpenSpec lacks:
  boot   - minimal role-based handoff for a new agent/context
  scope  - check git changes against a packet's files_allowed
  lint   - doc whitelist, token budgets, packet/tasks consistency, R-id refs
  prune  - shrink archived changes to proposal.md (merged specs live in openspec/specs)
  drop   - delete an abandoned change + one line in docs/DECISIONS.md
  bump   - in-place version bump of docs/DESIGN.md with bounded recent-deltas list
"""
from __future__ import annotations
import argparse, datetime as dt, fnmatch, json, re, shutil, subprocess, sys
from pathlib import Path

ROOT = Path.cwd()
CFG: dict = {}
FM_RE = re.compile(r"^---\n(.*?)\n---\n", re.S)
TASK_RE = re.compile(r"^- \[( |x|X)\] (T-[\w-]+)\s+(.*)$", re.M)
REQ_RE = re.compile(r"^###\s+Requirement:\s*(R-[\w-]+)", re.M)


def find_root() -> Path:
    for d in [Path.cwd().resolve(), *Path.cwd().resolve().parents]:
        if (d / "tools/relay/config.json").exists():
            return d
    sys.exit("relay: tools/relay/config.json not found")


def read(p): return p.read_text(encoding="utf-8")
def rel(p): return p.relative_to(ROOT).as_posix()
def today(): return dt.date.today().isoformat()


def tokens(t: str) -> int:
    a = sum(1 for c in t if ord(c) < 128)
    return a // 4 + (len(t) - a)


def fm(text: str) -> dict:
    m, out, key = FM_RE.match(text), {}, None
    if not m:
        return out
    for line in m.group(1).splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if line[:1] in " \t" and s.startswith("- ") and key:
            out.setdefault(key, [])
            if isinstance(out[key], list):
                out[key].append(s[2:].strip().strip("'\""))
            continue
        if ":" in line:
            k, v = line.split(":", 1); key, v = k.strip(), v.strip()
            if v.startswith("[") and v.endswith("]"):
                out[key] = [x.strip().strip("'\"") for x in v[1:-1].split(",") if x.strip()]
            else:
                out[key] = [] if v == "" else v.strip("'\"")
    return out


CH = lambda: ROOT / "openspec/changes"


def active_changes() -> list[Path]:
    return sorted(d for d in CH().iterdir() if d.is_dir() and d.name != "archive") if CH().exists() else []


def tasks_of(ch: Path) -> list[dict]:
    p = ch / "tasks.md"
    out = []
    if p.exists():
        for m in TASK_RE.finditer(read(p)):
            title = m.group(3)
            blocked = "BLOCKED:" in title
            out.append({"id": m.group(2), "done": m.group(1) != " ", "title": title.split(" — BLOCKED:")[0],
                        "blocked": title.split("BLOCKED:", 1)[1].strip() if blocked else ""})
    return out


def gate(ch: Path) -> str:
    p = ch / "analysis.md"
    if not p.exists():
        return "none"
    return "PASS" if "GATE: PASS" in read(p) else "FAIL"


def next_task(ch: Path):
    ts = tasks_of(ch); done = {t["id"] for t in ts if t["done"]}
    for t in ts:
        if t["done"] or t["blocked"]:
            continue
        pk = ch / "packets" / f"{t['id']}.md"
        deps = fm(read(pk)).get("depends_on", []) if pk.exists() else []
        if all(d in done for d in deps):
            return t
    return None


def cmd_boot(a):
    role = a.role or "executor"
    rc = CFG["roles"].get(role) or sys.exit(f"relay: unknown role {role}")
    chs = active_changes()
    ch = next((c for c in chs if c.name == a.change), None) if a.change else None
    if not ch:
        ch = next((c for c in chs if next_task(c)), chs[0] if chs else None)
    out = [f"# SpecRelay BOOT role={role} tier={rc['tier']}"]
    dv = fm(read(ROOT / "docs/DESIGN.md")).get("version", "?") if (ROOT / "docs/DESIGN.md").exists() else "?"
    out.append(f"DESIGN v{dv} | active changes: {', '.join(c.name for c in chs) or 'none'}")
    blockers, t = [], None
    for c in chs:
        blockers += [f"{c.name}/{x['id']}: {x['blocked']}" for x in tasks_of(c) if x["blocked"]]
    if ch:
        ts = tasks_of(ch)
        out.append(f"change={ch.name} gate={gate(ch)} tasks {sum(x['done'] for x in ts)}/{len(ts)} done")
        t = next_task(ch) if gate(ch) == "PASS" else None
        out.append(f"task={ch.name}/{t['id']} \"{t['title']}\"" if t else "task=none")
    if blockers:
        out += ["BLOCKERS:"] + [f"  - {b}" for b in blockers]
    sub = {"change": rel(ch) if ch else "<no-change>",
           "packet": rel(ch / "packets" / f"{t['id']}.md") if (ch and t) else "<no-packet>"}
    key = f"{ch.name}/{t['id']}" if (ch and t) else "<change>/<T-id>"
    out.append("READ ONLY:"); out += ["  - " + r.format(**sub) for r in rc["read"]]
    out.append("RULES:"); out += ["  - " + r.replace("{key}", key) for r in rc["rules"]]
    out.append("WHEN DONE:"); out += ["  - " + r.replace("{key}", key) for r in rc["on_done"]]
    print("\n".join(out))


def changed_files() -> list[str]:
    try:
        r = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=ROOT, capture_output=True, text=True, check=True)
    except Exception:
        return []
    return [l[3:].split(" -> ")[-1].strip('"') for l in r.stdout.splitlines()]


def cmd_scope(a):
    chn, tid = a.key.split("/", 1)
    ch = CH() / chn
    f = fm(read(ch / "packets" / f"{tid}.md"))
    allowed = (f.get("files_allowed") or []) + [rel(ch / "tasks.md")] + CFG.get("scope_ignore", [])
    forbidden = f.get("files_forbidden") or []
    bad = []
    for p in changed_files():
        if any(fnmatch.fnmatch(p, g) for g in forbidden):
            bad.append(f"{p} (forbidden)")
        elif not any(fnmatch.fnmatch(p, g) for g in allowed):
            bad.append(f"{p} (not in files_allowed)")
    if bad:
        print("SCOPE VIOLATIONS:\n" + "\n".join("  - " + b for b in bad)); sys.exit(1)
    print("scope ok")


def cmd_lint(a):
    errs, warns = [], []
    docs = [p for base in ("openspec", "docs") for p in (ROOT / base).rglob("*.md")]
    docs = [d for d in docs if "/schemas/" not in rel(d)]
    for d in docs:
        r = rel(d)
        if r.startswith("openspec/changes/archive/"):
            if d.name != "proposal.md":
                warns.append(f"archived extra file {r} (run `relay prune`)")
            continue
        if not any(fnmatch.fnmatch(r, g) for g in CFG["allowed_docs"]):
            errs.append(f"unregistered doc {r} (merge into an allowed doc or delete)")
    for g, lim in CFG["budgets"].items():
        for d in [ROOT / "AGENTS.md", *docs]:
            if d.exists() and fnmatch.fnmatch(rel(d), g):
                n = tokens(read(d))
                (errs if n > lim else warns if n > .85 * lim else []).append(f"budget {rel(d)} ~{n}/{lim} tok")
    req = set()
    for s in list((ROOT / "openspec/specs").rglob("spec.md")) + [p for c in active_changes() for p in (c / "specs").rglob("spec.md")]:
        req |= set(REQ_RE.findall(read(s)))
    for ch in active_changes():
        ts = {t["id"] for t in tasks_of(ch)}
        pk = {p.stem for p in (ch / "packets").glob("T-*.md")}
        if ts and gate(ch) != "PASS":
            errs.append(f"{ch.name}: tasks exist but analysis gate is not PASS")
        for m in sorted(ts - pk):
            errs.append(f"{ch.name}: task {m} has no packet")
        for m in sorted(pk - ts):
            errs.append(f"{ch.name}: packet {m} not listed in tasks.md")
        for p in (ch / "packets").glob("T-*.md"):
            text, f = read(p), fm(read(p))
            for k in CFG["packet"]["required_keys"]:
                if not f.get(k):
                    errs.append(f"{rel(p)}: '{k}' empty")
            for s in CFG["packet"]["required_sections"]:
                if f"\n## {s}" not in text:
                    errs.append(f"{rel(p)}: section '## {s}' missing")
            for r in f.get("spec_refs") or []:
                if r not in req:
                    errs.append(f"{rel(p)}: spec_ref {r} not found in openspec/specs or change delta")
    for c in (ROOT / "docs/knowledge/cards").glob("*.md"):
        f = fm(read(c))
        if f.get("status") != "VERIFIED" or not f.get("source"):
            errs.append(f"{rel(c)}: cards need status VERIFIED and a source")
    for w in warns: print("WARN ", w)
    for e in errs: print("ERROR", e)
    print(f"lint: {len(errs)} error(s), {len(warns)} warning(s)")
    sys.exit(1 if errs else 0)


def cmd_prune(a):
    n = 0
    for d in (CH() / "archive").iterdir() if (CH() / "archive").exists() else []:
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*"), reverse=True):
            if p.is_file() and p != d / "proposal.md":
                p.unlink(); n += 1
            elif p.is_dir() and not any(p.iterdir()):
                p.rmdir()
    print(f"prune: removed {n} file(s); archived changes keep proposal.md only (git keeps history)")


def cmd_drop(a):
    ch = CH() / a.change
    if not ch.is_dir():
        sys.exit(f"relay: no active change {a.change}")
    shutil.rmtree(ch)
    dec = ROOT / "docs/DECISIONS.md"
    dec.write_text(read(dec).rstrip("\n") + f"\n- {today()} DROPPED {a.change}: {a.reason}\n", encoding="utf-8")
    print(f"dropped {a.change}; recorded in docs/DECISIONS.md")


def cmd_bump(a):
    p = ROOT / "docs/DESIGN.md"; text = read(p)
    old = fm(text).get("version", "0.0.0"); ma, mi, pa = map(int, old.split("."))
    new = {"major": f"{ma+1}.0.0", "minor": f"{ma}.{mi+1}.0", "patch": f"{ma}.{mi}.{pa+1}"}[a.part]
    text = re.sub(r"^version:.*$", f"version: {new}", text, count=1, flags=re.M)
    text = re.sub(r"^updated:.*$", f"updated: {today()}", text, count=1, flags=re.M)
    head, sep, tail = text.partition("## Recent deltas\n")
    items = [l for l in tail.splitlines() if l.startswith("- ")]
    rest = "\n".join(l for l in tail.splitlines() if not l.startswith("- ") and l.strip())
    items = ([f"- v{new} ({today()}): {a.note}"] + items)[:CFG["recent_deltas"]]
    p.write_text(head + "## Recent deltas\n" + "\n".join(items) + "\n" + (rest + "\n" if rest else ""), encoding="utf-8")
    print(f"DESIGN.md v{old} -> v{new}")


def main():
    global ROOT, CFG
    ROOT = find_root(); CFG = json.loads(read(ROOT / "tools/relay/config.json"))
    ap = argparse.ArgumentParser(prog="relay"); sp = ap.add_subparsers(dest="c", required=True)
    s = sp.add_parser("boot"); s.add_argument("--role"); s.add_argument("--change"); s.set_defaults(fn=cmd_boot)
    s = sp.add_parser("scope"); s.add_argument("key"); s.set_defaults(fn=cmd_scope)
    s = sp.add_parser("lint"); s.set_defaults(fn=cmd_lint)
    s = sp.add_parser("prune"); s.set_defaults(fn=cmd_prune)
    s = sp.add_parser("drop"); s.add_argument("change"); s.add_argument("--reason", required=True); s.set_defaults(fn=cmd_drop)
    s = sp.add_parser("bump"); s.add_argument("part", choices=["major", "minor", "patch"])
    s.add_argument("--note", required=True); s.set_defaults(fn=cmd_bump)
    a = ap.parse_args(); a.fn(a)


if __name__ == "__main__":
    main()
