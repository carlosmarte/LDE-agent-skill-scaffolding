---
name: harness-scaffolding-setup
description: Set up a new or existing project so that several agent harnesses (Claude Code, Codex, Copilot, Grok Build, Antigravity, Muse Code, ...) work in it together. Shares instructions, skills and portable agents from AGENTS.md and the open standard .agents folder through symlinks, and keeps what cannot be shared in each harness's own files. Run only when the user invokes it by name.
disable-model-invocation: true
---

# Harness scaffolding setup

Set up one project for one or more harnesses, with a single copy of everything they can
share.

| Resource | Where it goes |
|---|---|
| Instructions | `AGENTS.md`, once for all harnesses |
| Skills | `.agents/skills/<name>/`, once. A harness that does not read that folder gets a symlink in its own |
| Agents that need only `name` and `description` | `.agents/agents/<name>.md`, once, symlinked in the same way |
| Everything else: hooks, policies, commands, memory, and agents that set tools or a model | Each harness's own files, never linked |

This skill holds the procedure and no vendor facts. Those come from the profiles of the
`harness-scaffolding-<id>` skills, which keep them current.

`<skill>` below is this skill's folder. Run commands from the root of the repository that
holds this skill, which has `.agents/` and `harness-snapshots/`. That may not be the
current project: if the skill is installed as a symlink, follow the link, for example
with `git -C <skill> rev-parse --show-toplevel`.
`<project>` is the project to set up, as an absolute path. If the script is missing, stop
and say so.

## Steps

1. **Choose the project and the harnesses.** Take them from the user's request. If no
   harness is named, look for harness folders in the project, propose those, and ask.
   The available ids are the `harness-scaffolding-<id>` skills. If a harness has none, ask
   the user to run `/harness-snapshot-skill-creator <vendor>` first.

2. **Plan.** This changes nothing. Repeat `--harness` for each one, so that links that
   one harness needs are not repeated for another that can read them.

   ```bash
   python3 .agents/skills/harness-snapshot-lib/scripts/scaffold.py plan \
     --harness <id> --harness <id> --root <project>
   ```

3. **Settle what the plan found.** Nothing is ever overwritten.
   - `conflict`: two copies, or a broken link. Compare them and ask the user which to keep.
   - `isolated` with a `--share` option: a skill or agent that sits in one harness's
     folder. Read it. If it does not depend on that harness's tools, variables or
     fields, offer to share it. `--share <kind>/<name>` moves it to `.agents` and
     links it back. Move only what the user agreed to.
   - `note`: tell the user, above all when a harness may ignore a limit on who can
     start a skill.

4. **Apply.** Run the same command with `apply` in place of `plan`, plus the agreed
   `--share` options.

5. **Create isolated files only if the user asked for them.** Use the paths the plan
   lists and the `formats` in `harness-snapshots/<id>.json`, not another harness's file.
   Some of those paths are also read by the harnesses the plan names, so choose one that
   is not if the content must stay with one harness. If a harness cannot load a shared
   agent, write a short agent in its own format that tells it to read and follow the
   shared file. Do not copy the text.

6. **Verify.** Run `plan` again: it must list no `todo`, and no `conflict` except those
   the user chose to leave. For each installed harness, use the `local_checks` in its
   profile to confirm that it lists the linked skills and agents.

7. **Report** what is shared, what is linked, what stays isolated and why, and any
   open `conflict` or `note`.
