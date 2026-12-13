#!/usr/bin/env python3
"""video-hook-audit · one-command installer for every mainstream agent host.

Pure standard library, Windows / macOS / Linux. Run from the repository root:

    python install.py --list                 # show discovered hosts
    python install.py --all --dry-run        # preview
    python install.py --all                  # install to every host already on this machine
    python install.py --host cursor          # install to one host
    python install.py --project              # install into ./.agents/skills (repo-local)
    python install.py --path "/some/skills"  # custom skills root
    python install.py --host codex --verify
    python install.py --host codex --uninstall

Only skills roots that already exist are touched by default; use --create-root
to create roots for hosts that are not installed yet. --project and --path are
explicit overrides and always create their target.

The installer never modifies the repository itself. WorkBuddy needs
`agent_created: true` in SKILL.md frontmatter; all other hosts get it removed.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

SKILL_NAME = "video-hook-audit"
HOME = Path.home()
REPO = Path(__file__).resolve().parent
BUNDLE = ("SKILL.md", "references", "scripts", "examples", "agents")
MANIFEST = ".video-hook-audit-installs.json"
FM = re.compile(r"^---[ \t]*\r?\n(.*?)\r?\n---", re.S)

# name -> (default skills root, needs WorkBuddy's agent_created flag, how to invoke)
HOSTS: dict[str, tuple[Path, bool, str]] = {
    "workbuddy": (HOME / ".workbuddy" / "skills", True, "auto / trigger words"),
    "claude":    (HOME / ".claude" / "skills", False, "/video-hook-audit"),
    "codex":     (HOME / ".codex" / "skills", False, "$video-hook-audit"),
    "cursor":    (HOME / ".cursor" / "skills", False, "/video-hook-audit or auto"),
    "agents":    (HOME / ".agents" / "skills", False, "generic user-level root"),
    "copilot":   (HOME / ".copilot" / "skills", False, "see host docs"),
    "gemini":    (HOME / ".gemini" / "skills", False, "auto"),
    "openclaw":  (HOME / ".openclaw" / "skills", False, "auto"),
    "hermes":    (HOME / ".hermes" / "skills", False, "see host docs"),
}
PROJECT_DIRS = (".agents/skills", ".cursor/skills", ".claude/skills",
                ".codex/skills", ".workbuddy/skills")


def transform(text: str, needs_agent_created: bool) -> str:
    """Host-specific frontmatter adjustment; everything else byte-identical."""
    if needs_agent_created and "agent_created:" not in text:
        return text.replace("---\n", "---\nagent_created: true\n", 1)
    if not needs_agent_created:
        return re.sub(r"^agent_created:.*\r?\n", "", text, count=1, flags=re.M)
    return text


def bundle_files() -> list[Path]:
    out = []
    for name in BUNDLE:
        p = REPO / name
        if p.is_file():
            out.append(p)
        elif p.is_dir():
            out.extend(f for f in sorted(p.rglob("*")) if f.is_file())
    return out


def validate_source() -> str | None:
    skill = REPO / "SKILL.md"
    if not skill.is_file():
        return "SKILL.md not found next to install.py"
    m = FM.match(skill.read_text(encoding="utf-8", errors="replace"))
    if not (m and re.search(r"^name:", m.group(1), re.M)
            and re.search(r"^description:", m.group(1), re.M)):
        return "SKILL.md frontmatter needs name and description"
    return None


def manifest(root: Path) -> dict:
    p = root / MANIFEST
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def write_manifest(root: Path, data: dict) -> None:
    (root / MANIFEST).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")


def install(root: Path, needs_flag: bool, args) -> dict:
    dest = root / SKILL_NAME
    r = {"root": str(root), "target": str(dest), "action": ""}
    if args.verify:
        return verify(root, needs_flag)
    if args.uninstall:
        own = SKILL_NAME in manifest(root).get("skills", {})
        if not dest.exists() or not own:
            return {**r, "action": "nothing-to-do"}
        if args.dry_run:
            return {**r, "action": "would-uninstall"}
        shutil.rmtree(dest)
        man = manifest(root)
        man.get("skills", {}).pop(SKILL_NAME, None)
        write_manifest(root, man)
        return {**r, "action": "uninstalled"}

    if dest.exists() and not args.force:
        current = dest / "SKILL.md"
        wanted = transform((REPO / "SKILL.md").read_bytes().decode("utf-8"), needs_flag)
        if current.is_file() and current.read_bytes().decode("utf-8") == wanted:
            return {**r, "action": "already-current"}
        if SKILL_NAME not in manifest(root).get("skills", {}):
            return {**r, "action": "skipped", "reason": "exists but not installed by this tool; use --force"}
    if args.dry_run:
        return {**r, "action": "would-install", "files": len(bundle_files())}
    root.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    files = bundle_files()
    for f in files:
        rel = f.relative_to(REPO)
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if rel.as_posix() == "SKILL.md":
            out.write_bytes(transform(f.read_bytes().decode("utf-8"), needs_flag).encode("utf-8"))
        else:
            shutil.copy2(f, out)
    man = manifest(root)
    man.setdefault("skills", {})[SKILL_NAME] = {"source": str(REPO), "files": len(files)}
    write_manifest(root, man)
    return {**r, "action": "installed", "files": len(files)}


def verify(root: Path, needs_flag: bool) -> dict:
    dest = root / SKILL_NAME
    r = {"root": str(root), "target": str(dest), "action": ""}
    skill = dest / "SKILL.md"
    if not dest.exists():
        return {**r, "action": "missing"}
    if not skill.is_file():
        return {**r, "action": "broken", "reason": "no SKILL.md"}
    text = skill.read_bytes().decode("utf-8")
    m = FM.match(text)
    if not (m and re.search(r"^name:", m.group(1), re.M)
            and re.search(r"^description:", m.group(1), re.M)):
        return {**r, "action": "broken", "reason": "frontmatter missing name/description"}
    flag_ok = ("agent_created:" in m.group(1)) == needs_flag
    missing = []
    for ref in set(re.findall(r"`((?:references|scripts|examples|agents)/[^`]+)`", text)):
        if "(skill_dir)" in ref or "{" in ref:
            continue
        p = (dest / ref.split("#")[0]).resolve()
        if not p.is_file():
            missing.append(ref)
    r.update({"action": "ok" if flag_ok and not missing else "broken",
              "files": len([f for f in dest.rglob("*") if f.is_file()]),
              "frontmatter_ok": flag_ok, "missing_links": len(missing)})
    return r


def resolve(args) -> list[tuple[str, Path, bool, str | None]]:
    """[(label, root, needs_agent_created, skip_reason)]"""
    if args.path:
        return [("custom", Path(args.path).expanduser().resolve(), args.host == "workbuddy", None)]
    if args.project:
        base = Path(args.project_root or ".").expanduser().resolve()
        return [(p, base / Path(p), False, None) for p in PROJECT_DIRS]
    hosts = list(HOSTS) if args.all or args.host == "all" else [args.host]
    out = []
    for h in hosts:
        if h not in HOSTS:
            out.append((h, Path("n/a"), False, "unknown host"))
            continue
        root, flag, _ = HOSTS[h]
        skip = None if root.is_dir() or args.create_root else "host root not present (use --create-root)"
        out.append((h, root, flag, skip))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="all", help="one of: " + ", ".join(HOSTS))
    ap.add_argument("--all", action="store_true", help="install to every discovered host")
    ap.add_argument("--project", action="store_true", help="install into project-level skills dirs")
    ap.add_argument("--project-root", help="project directory for --project (default: cwd)")
    ap.add_argument("--path", help="custom skills root (overrides --host)")
    ap.add_argument("--create-root", action="store_true")
    ap.add_argument("--force", action="store_true", help="overwrite a non-installer-owned copy")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    err = validate_source()
    if err:
        print(f"source error: {err}", file=sys.stderr)
        return 2
    rows = resolve(args)
    if args.list:
        for label, root, flag, skip in rows:
            dest = root / SKILL_NAME
            print(f"{label:16s} {'[ON] ' if root.is_dir() else '[OFF]'} {root}  "
                  f"{'installed' if dest.exists() else '-':10s} {skip or ''}")
        print(f"\n{len(HOSTS)} hosts known · invoke in an agent by its own convention")
        return 0

    results = []
    for label, root, flag, skip in rows:
        if skip and not (args.verify or args.uninstall):
            results.append({"root": str(root), "action": "skipped", "reason": skip, "label": label})
            continue
        results.append({"label": label, **install(root, flag, args)})
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for r in results:
            detail = r.get("reason") or (f"files={r['files']}" if "files" in r else "")
            print(f"  {r.get('label', 'custom'):16s} {r['action']:20s} {detail}")
    bad = [r for r in results if r["action"] == "broken"]
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
