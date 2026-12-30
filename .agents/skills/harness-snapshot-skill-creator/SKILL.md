---
name: harness-snapshot-skill-creator
description: Create a vendor-specific harness scaffolding skill (harness-scaffolding-<id>) from a fetched harness snapshot. The generated skill has the vendor's doc URLs, paths and terms built in, and adds stricter validation, snapshot comparison and a change log to harness-snapshot. Run only when the user invokes it by name.
disable-model-invocation: true
---

# Harness snapshot skill creator

Turn one harness snapshot into a skill that keeps that snapshot current.

The snapshot is the only source of vendor facts. A script copies them into the
new skill's `assets/profile.json`. Do not add vendor facts from memory, to the
skill or to the profile: if one is missing, fetch it into the snapshot first.

`<skill>` below is this skill's folder. Run commands from the project root.

`harness-snapshot-lib` holds the shared script. It is never loaded or invoked as a
skill: run its script by path, as shown below. If the script is missing, stop and
say so.

## Steps

1. **Get a snapshot.** Invoke the `harness-snapshot` skill with the skill tool: it is
   not loaded automatically. If it cannot be invoked, read
   `<skill>/../harness-snapshot/SKILL.md` in full instead. Its recording rules apply
   to the steps below. If `harness-snapshots/<id>.json` exists, reuse it unless the
   user wants it refreshed or its `schema_version` is older than the template's. Otherwise follow the skill for the vendor the user named.

2. **Add the vendor data** the new skill needs, under the snapshot's `vendor` key.
   Leave out a key if the docs have nothing for it.
   - `doc_urls`: official pages that no single faculty cites, such as a
     configuration reference that documents the scaffolding paths.
   - `formats`: schemas of documented configuration files that no faculty covers, such
     as MCP servers, plugin manifests and general settings. Same shape and rules as a
     faculty's `formats`.
   - `local_checks`: documented read-only commands that show what the harness has
     loaded, such as one that lists active configuration.

   ```json
   {
     "doc_urls": ["<official URL>"],
     "formats": [],
     "local_checks": [
       {"command": "<exact command>", "purpose": "<what it shows>", "source": "<official URL>"}
     ]
   }
   ```

3. **Validate the snapshot.** This also compares recorded fields with the vendor's
   published schemas.

   ```bash
   python3 <skill>/../harness-snapshot-lib/scripts/snapshot.py validate harness-snapshots/<id>.json
   ```

   Fix every `error`. For each `review`, open the cited page: correct the
   snapshot, or keep the value if the page supports it in other words. A `warning`
   that a format has no fields, or fields without a type, means a schema is missing:
   look for it before you go on.

4. **Create the skill.**

   ```bash
   python3 <skill>/scripts/create_vendor_skill.py harness-snapshots/<id>.json \
     --link-dir .claude/skills
   ```

   It writes the skill to `faculties/skills/harness-scaffolding-<id>`, symlinks it into
   the folder that holds this skill (`.agents/skills`), links each `--link-dir` to
   that entry, and starts the change log if there is none. Leave out `--link-dir` if the project
   has no `.claude/skills`. An existing skill is never overwritten.

5. **Check the result.** Read the generated `SKILL.md`. Add a vendor-specific step
   only if the vendor needs one that the profile cannot express, and describe the
   procedure, not facts about the harness.

6. **Report** the skill's path and name, the faculties covered, which formats have a
   published schema, and any `review`
   item you kept, with the reason.

## What the generated skill does

It runs only when the user types `/harness-scaffolding-<id>`. Keep
`disable-model-invocation: true` in its frontmatter, and do not invoke it yourself.

It invokes `harness-snapshot` for the research process and starts from the built-in
URLs. It writes a candidate file, so a failed run never damages the current
snapshot. Accepting the candidate validates it, archives the old snapshot, logs
the differences and rebuilds the profile, which keeps the built-in URLs and paths
in step with the vendor.
