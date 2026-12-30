---
name: harness-snapshot-skill-creator
description: Create a harness scaffolding skill (harness-scaffolding-<id>) for one vendor from a fetched harness snapshot. The generated skill sets up new or existing projects for that harness - it shares instructions, skills and portable agents from AGENTS.md and .agents through symlinks, and keeps what cannot be shared in the harness's own files. It also refreshes, validates and compares the vendor's snapshot. Run only when the user invokes it by name.
disable-model-invocation: true
---

# Harness snapshot skill creator

Turn one harness snapshot into a skill that sets up projects for that harness and keeps
the snapshot current.

The snapshot is the only source of vendor facts. A script copies them into the
new skill's `assets/profile.json`. Do not add vendor facts from memory, to the
skill or to the profile: if one is missing, fetch it into the snapshot first.

`<skill>` below is this skill's folder. Run commands from the project root.

`harness-snapshot-lib` holds the shared scripts. It is never loaded or invoked as a
skill: run its scripts by path, as shown below. If a script is missing, stop and
say so.

## Steps

1. **Get a snapshot.** Invoke the `harness-snapshot` skill with the skill tool: it is
   not loaded automatically. If it cannot be invoked, read
   `<skill>/../harness-snapshot/SKILL.md` in full instead. Its recording rules apply
   to the steps below. If `harness-snapshots/<id>.json` exists, reuse it unless the
   user wants it refreshed or its `schema_version` is older than the template's.
   Otherwise follow the skill for the vendor the user named.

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

3. **Check the project locations.** The generated skill decides what to link, and where,
   from the `project` entries in `locations`. Compare these with the cited pages:

   | Faculty | What to check | Effect |
   |---|---|---|
   | `instructions` | `AGENTS.md` is listed only if the harness reads it | Listed: used directly. Not listed: instructions stay isolated |
   | `skills` | `.agents/skills` is listed only if the harness reads it | Listed: no links. Not listed: links go in the harness's own folder |
   | `agents` | `.agents/agents` as for skills, and the path shows the file type, such as `<name>.toml` | Only Markdown agents can be linked. Other types stay isolated |
   | `hooks`, `policies`, `commands`, `memory` | Every project path is listed | Shown as the harness's own files, never linked |

   - List the harness's own folder before folders it reads for compatibility with another
     harness: links go in the first one that has no `surface`.
   - Set `surface` if only some surfaces read a folder. Otherwise a link there counts as
     enough for all of them.
   - Record in `notes` what the docs say about following symlinks, if anything.

4. **Validate the snapshot.** This also compares recorded fields with the vendor's
   published schemas.

   ```bash
   python3 <skill>/../harness-snapshot-lib/scripts/snapshot.py validate harness-snapshots/<id>.json
   ```

   Fix every `error`. For each `review`, open the cited page: correct the
   snapshot, or keep the value if the page supports it in other words. A `warning`
   that a format has no fields, or fields without a type, means a schema is missing:
   look for it before you go on.

5. **Create the skill.**

   ```bash
   python3 <skill>/scripts/create_vendor_skill.py harness-snapshots/<id>.json \
     --link-dir .claude/skills
   ```

   It writes the skill to `faculties/skills/harness-scaffolding-<id>`, symlinks it into
   the folder that holds this skill (`.agents/skills`), links each `--link-dir` to
   that entry, and starts the change log if there is none. Leave out `--link-dir` if the
   project has no `.claude/skills`. An existing skill is never overwritten.

6. **Check the scaffolding.** `plan` changes nothing, so it is safe to run here:

   ```bash
   python3 <skill>/../harness-snapshot-lib/scripts/scaffold.py plan \
     --profile faculties/skills/harness-scaffolding-<id>/assets/profile.json --root .
   ```

   Each faculty must come out as step 3 predicts: `ok` if the harness reads the shared
   place, `todo` with a link in its own folder if it does not, and `isolated` for the
   rest. If not, correct the snapshot, not the profile. Then delete the new skill and its
   symlinks, and repeat from step 4. Do not run `apply`: setting up a project is for the
   user to start. A harness with no project files has nothing to set up, which is a valid
   result.

7. **Check the text.** Read the generated `SKILL.md`. Add a vendor-specific step
   only if the vendor needs one that the profile cannot express, and describe the
   procedure, not facts about the harness.

8. **Report** the skill's path and name, then:
   - what the harness shares directly, what it needs links for, and what stays isolated;
   - what the docs do not settle, such as whether it follows symlinks;
   - which formats have a published schema;
   - any `review` item you kept, with the reason.

   Tell the user to run `/harness-scaffolding-<id>` to set up a project for this harness, or
   `/harness-scaffolding-setup` for several.

## What the generated skill does

It runs only when the user types `/harness-scaffolding-<id>`. Keep
`disable-model-invocation: true` in its frontmatter, and do not invoke it yourself.

To set up a project, it follows `harness-scaffolding-setup`, which holds the procedure for
every harness and runs `scaffold.py` with the vendor's profile. Instructions, skills and
portable agents live once in `AGENTS.md` and `.agents/`, and are symlinked for a harness
that does not read them there. Hooks, policies and other vendor formats stay in the
harness's own files.

To refresh, it invokes `harness-snapshot` for the research process and starts from the
built-in URLs. It writes a candidate file, so a failed run never damages the current
snapshot. Accepting the candidate validates it, archives the old snapshot, logs
the differences and rebuilds the profile, which keeps the built-in URLs and paths
in step with the vendor.
