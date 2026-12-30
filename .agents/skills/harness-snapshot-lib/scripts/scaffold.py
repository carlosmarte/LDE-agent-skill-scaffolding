#!/usr/bin/env python3
"""Set up a project for one or more harnesses without duplicating shared files.

Shared files live once in the open standard places: AGENTS.md, .agents/skills and
.agents/agents. A harness that does not read those places gets relative symlinks to
them. Everything else stays in the harness's own files. Harness paths come from the
profiles, so this script contains no vendor facts.
"""
import argparse
import os
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # keep the shared skill folder clean
sys.path.insert(0, str(Path(__file__).resolve().parent))
import snapshot as lib  # noqa: E402

SHARED = {"skills": ".agents/skills", "agents": ".agents/agents"}
INSTRUCTIONS = "AGENTS.md"
SKILLS = Path(__file__).resolve().parents[2]
ISOLATED = ("commands", "hooks", "policies", "memory")
# Every other agent field takes values, such as tool or model names, that differ by vendor.
PORTABLE_AGENT_FIELDS = {"name", "description"}
# Fields that limit who may start a skill. A harness that lacks them ignores the limit.
LIMIT_FIELDS = ("disable-model-invocation", "user-invocable")
STARTER = """# {name}

## Shared agent files

- Put instructions for every agent in this file.
- Put skills in `.agents/skills/<name>/SKILL.md`. Harnesses that read another folder
  get a symlink to it. Edit the source, not the link.
- Put agents in `.agents/agents/<name>.md` if `name` and `description` are the only
  frontmatter fields they need.
- Keep files that only one harness understands, such as hooks and permissions, in that
  harness's own folder.
"""


class Report:
    def __init__(self):
        self.lines = []
        self.actions = {}  # path -> (label, function), so two harnesses never repeat one
        self.conflicts = 0

    def add(self, state, text):
        if (state, text) not in self.lines:
            self.lines.append((state, text))
            self.conflicts += state == "conflict"

    def act(self, path, label, function):
        self.actions.setdefault(path, (label, function))


def project_paths(profile, faculty):
    """(path, surface) for each project location."""
    return [(loc["path"], loc["surface"]) for loc in profile["faculties"][faculty]["locations"]
            if loc["scope"] == "project"]


def folder_of(path):
    """Split a documented path into its fixed folder and the file part.

    '.x/skills/<name>/SKILL.md' -> ('.x/skills', '/SKILL.md'), '.x/agents/<name>.toml' ->
    ('.x/agents', '.toml'), '.x/hooks.json' -> ('.x', '/hooks.json'), '.x/skills/' -> ('.x/skills', '')
    """
    parts = path.strip("/").split("/")
    first = next((i for i, part in enumerate(parts) if re.search(r"[<*]", part)), None)
    extension = Path(parts[-1]).suffix
    if first is None:
        return ("/".join(parts[:-1]), f"/{parts[-1]}") if extension else ("/".join(parts), "")
    if re.search(r"[<*]", parts[-1]):
        return "/".join(parts[:first]), extension
    return "/".join(parts[:first]), f"/{parts[-1]}"


def place_of(path):
    """What two harnesses must have in common to read the same file: a file, or a folder."""
    folder, name = folder_of(path)
    return path if name.startswith("/") and not re.search(r"[<*]", path) else folder


def folders(profile, kind):
    """Folders that hold this kind of file in the shared format, as (folder, surface)."""
    suffixes = {"skills": ("", "/SKILL.md"), "agents": ("", ".md")}[kind]
    found = []
    for path, surface in project_paths(profile, kind):
        folder, suffix = folder_of(path)
        # Only dot folders are scanned in place. Others, such as app packages, are built.
        if suffix in suffixes and folder.startswith(".") and (folder, surface) not in found:
            found.append((folder, surface))
    return found


def frontmatter(path):
    """Top-level frontmatter field names."""
    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.match(r"---\s*\n(.*?)\n---\s*(?:\n|$)", text, re.S)
    return set(re.findall(r"^([\w-]+)\s*:", match[1], re.M)) if match else set()


def entries(folder, kind):
    """Skills or agent files directly inside a folder, broken links included."""
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.iterdir()):
        if path.is_symlink() and not path.exists():
            found.append(path)
        elif kind == "skills" and (path / "SKILL.md").is_file():
            found.append(path)
        elif kind == "agents" and path.is_file() and path.suffix == ".md":
            found.append(path)
    return found


def same(a, b):
    return a.exists() and b.exists() and a.resolve() == b.resolve()


def not_portable(path):
    """Why an agent file cannot be shared, or None."""
    fields = frontmatter(path)
    extra, missing = fields - PORTABLE_AGENT_FIELDS, PORTABLE_AGENT_FIELDS - fields
    if missing:
        return f"it has no {' or '.join(sorted(missing))} field"
    if extra:
        return f"it uses fields that differ by harness: {', '.join(sorted(extra))}"
    return None


def make_link(link, source):
    link.parent.mkdir(parents=True, exist_ok=True)
    # Resolve the link's folder: ".." is taken from its real place.
    link.symlink_to(os.path.relpath(source.parent.resolve() / source.name, link.parent.resolve()))


def readers(everyone, profile, path):
    """Other known harnesses that read the same project path."""
    others = set()
    for other in everyone.values():
        if other["id"] != profile["id"]:
            for faculty in other["faculties"]:
                if any(place_of(path) == place_of(p) for p, _ in project_paths(other, faculty)):
                    others.add(other["product"])
    return f" (also read by {', '.join(sorted(others))})" if others else ""


def plan_instructions(report, root, profile, everyone):
    paths = [path for path, _ in project_paths(profile, "instructions")]
    if INSTRUCTIONS not in paths:
        report.add("isolated", f"instructions: {', '.join(paths) or 'no project file'}")
        return
    known = {path for p in everyone.values() for path, _ in project_paths(p, "instructions")
             if path.endswith(".md") and not re.search(r"[<*]", path)} - {INSTRUCTIONS}
    shared = root / INSTRUCTIONS
    others = []
    for path in sorted(known):
        file = root / path
        # Compare real names: some file systems ignore case.
        if file.is_file() and file.name in os.listdir(file.parent) and not same(file, shared):
            others.append(path)
    if os.path.lexists(shared):
        report.add("ok", f"{INSTRUCTIONS} is read directly")
        mine = [path for path in others if path in paths]
        if mine:
            report.add("note", f"{profile['product']} also knows {', '.join(mine)}, which may replace "
                               f"or repeat {INSTRUCTIONS}: see precedence in faculties.instructions")
    elif others:
        report.add("note", f"{INSTRUCTIONS} not created, because it could hide {', '.join(others)}: "
                           f"move the shared guidance to {INSTRUCTIONS} first")
    else:
        report.act(shared, f"write {INSTRUCTIONS}",
                   lambda: lib.write_atomic(shared, STARTER.format(name=root.name)))


def plan_shared(report, root, profile, everyone, kind):
    product, places = profile["product"], folders(profile, kind)
    shared = root / SHARED[kind]
    sources = entries(shared, kind)
    if not places:
        paths = ", ".join(path for path, _ in project_paths(profile, kind))
        report.add("isolated", f"{kind}: {paths or 'no project file'}")
        if paths and sources:
            report.add("note", f"{product} cannot load {SHARED[kind]}: give it its own file for each "
                               f"one it needs, which points to the shared file")
        return
    native = any(folder == SHARED[kind] for folder, _ in places)
    everywhere = [folder for folder, surface in places if surface is None]
    own = (everywhere or [places[0][0]])[0]
    if native:
        report.add("ok", f"{SHARED[kind]} is read directly")
    if kind == "skills" and not shared.exists():
        report.act(shared, f"create {SHARED[kind]}/", lambda: shared.mkdir(parents=True))

    for source in sources:
        label = f"{SHARED[kind]}/{source.name}"
        if not source.exists():
            report.add("conflict", f"{label} is a broken link")
            continue
        if kind == "agents":
            reason = not_portable(source)
            if reason:
                report.add("note" if native else "isolated", f"{label} is not portable: {reason}")
                if not native:
                    continue
        else:
            known = profile.get("skill_fields") or []
            limits = [field for field in LIMIT_FIELDS
                      if known and field in frontmatter(source / "SKILL.md") and field not in known]
            if limits:
                report.add("note", f"{label}: {product} does not document {', '.join(limits)}, "
                                   f"so it may ignore that limit")
        if native:
            continue
        seen = next((f for f in everywhere if same(root / f / source.name, source)), None)
        link = root / own / source.name
        if seen:
            report.add("ok", f"{label} is linked in {seen}")
        elif os.path.lexists(link):
            report.add("conflict", f"{own}/{source.name} is not a link to {label}: merge or rename one")
        elif not link.parent.resolve().is_relative_to(root):
            report.add("conflict", f"{own} leads outside the project")
        else:
            report.act(link, f"link {own}/{source.name} -> {label}",
                       lambda link=link, source=source: make_link(link, source))
            if kind == "agents":
                report.add("note", f"check that {product} lists the linked agents: its docs may not "
                                   f"say that it follows links to agent files")

    targets = {source.resolve() for source in sources if source.exists()}
    names = {source.name for source in sources}
    for folder in dict.fromkeys(folder for folder, _ in places if folder != SHARED[kind]):
        for path in entries(root / folder, kind):
            if not path.exists():
                report.add("conflict", f"{folder}/{path.name} is a broken link")
            elif path.resolve() not in targets and path.name not in names:
                reason = not_portable(path) if kind == "agents" else None
                advice = (f"not portable: {reason}" if reason
                          else f"--share {kind}/{path.name} would share it")
                report.add("isolated", f"{folder}/{path.name}{readers(everyone, profile, folder)}; {advice}")
            elif path.resolve() not in targets and (native or folder != own):
                report.add("conflict", f"{folder}/{path.name} has the same name as "
                                       f"{SHARED[kind]}/{path.name} but is a different copy")


def plan_isolated(report, profile, everyone):
    for faculty in ISOLATED:
        paths = dict.fromkeys(path for path, _ in project_paths(profile, faculty)
                              if folder_of(path)[0] not in (SHARED["skills"],))
        text = "; ".join(path + readers(everyone, profile, path) for path in paths)
        report.add("isolated", f"{faculty}: {text or 'no project file'}")


def plan_share(root, profiles, item):
    """Validate one --share item and return (source, target)."""
    kind, _, name = item.partition("/")
    if kind not in SHARED or not name or name in (".", "..") or "/" in name:
        raise lib.InputError(f"--share takes skills/<name> or agents/<file>.md, not {item!r}")
    target = root / SHARED[kind] / name
    if os.path.lexists(target):
        raise lib.InputError(f"already exists: {target}")
    places = dict.fromkeys(f for p in profiles for f, _ in folders(p, kind) if f != SHARED[kind])
    found = [path for f in places for path in entries(root / f, kind) if path.name == name]
    real = [path for path in found if not path.is_symlink()]
    if len(real) != 1:
        raise lib.InputError(f"{item}: expected one real copy in {', '.join(places) or 'no folder'}, "
                             f"found {len(real)}")
    if not real[0].resolve().is_relative_to(root) or not target.parent.resolve().is_relative_to(root):
        raise lib.InputError(f"{item}: leads outside the project")
    if kind == "agents" and not_portable(real[0]):
        raise lib.InputError(f"{item} cannot be shared: {not_portable(real[0])}")
    return real[0], target


def move_and_link(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    source.rename(target)
    make_link(source, target)


def profile_of(harness):
    """The profile of the vendor skill next to this library."""
    path = SKILLS / f"harness-scaffolding-{harness}" / "assets" / "profile.json"
    if not path.is_file():
        known = sorted(p.parents[1].name.removeprefix("harness-scaffolding-")
                       for p in SKILLS.glob("harness-scaffolding-*/assets/profile.json"))
        raise lib.InputError(f"no skill for harness {harness!r}; available: {', '.join(known) or 'none'}")
    return path


def run(args):
    root = args.root.resolve()
    if not root.is_dir():
        raise lib.InputError(f"no such folder: {root}")
    paths = list(dict.fromkeys([*args.profile, *map(profile_of, args.harness)]))
    if not paths:
        raise lib.InputError("give at least one --harness or --profile")
    profiles = [lib.load(path) for path in paths]
    everyone = {p["id"]: p for p in profiles}
    for path in paths:  # the other vendor skills next to this one
        for other in sorted(path.resolve().parents[2].glob("harness-scaffolding-*/assets/profile.json")):
            data = lib.load(other)
            everyone.setdefault(data["id"], data)

    apply = args.command == "apply"
    # Check every item before moving any.
    for source, target in [plan_share(root, profiles, item) for item in dict.fromkeys(args.share)]:
        if apply:
            move_and_link(source, target)
        print(f"{'done' if apply else 'todo'}      move {source.relative_to(root)} to "
              f"{target.relative_to(root)} and link it back")

    conflicts, done = 0, set()
    for profile in profiles:
        report = Report()
        print(f"\n{profile['product']} in {root}")
        if any(project_paths(profile, faculty) for faculty in profile["faculties"]):
            plan_instructions(report, root, profile, everyone)
            for kind in SHARED:
                plan_shared(report, root, profile, everyone, kind)
            plan_isolated(report, profile, everyone)
        else:
            report.add("isolated", "this harness documents no project files, so there is nothing to set up")
        for path, (label, function) in report.actions.items():
            if path in done:
                continue
            done.add(path)
            if apply:
                function()
            print(f"  {'done' if apply else 'todo':<9} {label}")
        for state in ("conflict", "ok", "isolated", "note"):
            for found, text in report.lines:
                if found == state:
                    print(f"  {state:<9} {text}")
        conflicts += report.conflicts
    return 1 if conflicts else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("plan", "apply"), help="plan changes nothing")
    parser.add_argument("--harness", action="append", default=[], metavar="ID",
                        help="a harness that has a harness-scaffolding-<id> skill; repeatable")
    parser.add_argument("--profile", type=Path, action="append", default=[],
                        help="a vendor skill's assets/profile.json; repeatable")
    parser.add_argument("--root", type=Path, default=Path("."), help="the project to set up")
    parser.add_argument("--share", action="append", default=[], metavar="KIND/NAME",
                        help="move a harness's own skill or agent to .agents and link it back; repeatable")
    try:
        return run(parser.parse_args())
    except (lib.InputError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
