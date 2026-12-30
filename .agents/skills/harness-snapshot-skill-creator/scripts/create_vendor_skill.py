#!/usr/bin/env python3
"""Create a vendor scaffolding skill from a harness snapshot. Contains no vendor facts."""
import argparse
import json
import os
import re
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True  # keep the shared skill folder clean
sys.path.insert(0, str(SKILL.parent / "harness-snapshot-lib" / "scripts"))
import snapshot as lib  # noqa: E402

DESCRIPTION = (
    "Set up a new or existing project for {product} ({vendor_name}): share instructions, skills "
    "and agents from the open standard .agents folder through symlinks, and keep what cannot be "
    "shared in {product}'s own files. Also refreshes, validates and compares the {product} harness "
    "snapshot, and answers how {product} is structured and where it loads instructions, "
    "skills, commands, agents, hooks, policies or memory from. Has {product}'s official doc "
    "URLs and paths built in. Run only when the user invokes it by name."
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--skills-dir", type=Path, default=Path("faculties/skills"),
                        help="where to create the skill (default: faculties/skills)")
    parser.add_argument("--link-dir", type=Path, action="append", default=[],
                        help="another skills folder to symlink the new skill into; repeatable "
                             "(the folder that holds this skill is always linked)")
    args = parser.parse_args()
    try:
        snap = lib.load(args.snapshot)
        found = lib.validate(snap, offline=True)
        if found.count("error"):
            found.print()
            raise lib.InputError("fix the snapshot first")
        if args.snapshot.name != f"{snap['id']}.json":
            raise lib.InputError(f"the snapshot must be named {snap['id']}.json")
        name = f"harness-scaffolding-{snap['id']}"
        if len(name) > 64:
            raise lib.InputError(f"skill name is over 64 characters: {name}")
        skills_dir = args.skills_dir.resolve()
        for sibling in ("harness-snapshot", "harness-snapshot-lib", "harness-scaffolding-setup"):
            if not (SKILL.parent / sibling / "SKILL.md").is_file():
                raise lib.InputError(f"{SKILL.parent} needs the {sibling} skill")
        target = skills_dir / name
        # Tools load skills only from their standard folders, so link the source there.
        links = dict.fromkeys(folder.resolve() / name for folder in [SKILL.parent, *args.link_dir])
        links.pop(target, None)
        for path in (target, *links):
            if os.path.lexists(path):
                raise lib.InputError(f"already exists: {path}")
        for link in links:
            if not link.parent.is_dir():
                raise lib.InputError(f"no such folder: {link.parent}")
    except lib.InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    values = {key: " ".join(snap[key].split()) for key in ("id", "product", "vendor_name")}
    description = DESCRIPTION.format(**values)
    if len(description) > 1024:
        print("error: product or vendor_name is too long", file=sys.stderr)
        return 2
    values["name"] = name
    # Not relative to the new skill: ".." from a symlinked folder leads to its source.
    values["shared_skills"] = Path(os.path.relpath(SKILL.parent)).as_posix()
    values["description"] = json.dumps(description, ensure_ascii=False)  # valid YAML string
    template = (SKILL / "assets" / "vendor-skill.template.md").read_text(encoding="utf-8")
    text = re.sub(r"\{\{(\w+)\}\}", lambda match: values[match[1]], template)

    lib.write_atomic(target / "assets" / "profile.json", lib.dump(lib.build_profile(snap)))
    lib.write_atomic(target / "SKILL.md", text)
    print(f"Created: {target}")
    main_link = SKILL.parent / name
    for link in links:
        # This skill's folder links to the source; other folders link to this folder.
        source = target if link == main_link else main_link
        link.symlink_to(os.path.relpath(source, link.parent))
        print(f"Linked: {link}")
    if not (args.snapshot.parent / f"{snap['id']}.changelog.md").exists():
        log = lib.append_log(args.snapshot, snap, "First snapshot. Nothing to compare.")
        print(f"Log: {log}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
