# LDE-agent-skill-scaffolding

## Skill locations

- Edit skills in `.agents/skills/<name>/`. `.claude/skills/<name>` is a symlink to it.
- Exception: edit `harness-scaffolding-setup` and the generated
  `harness-scaffolding-<id>` skills in `faculties/skills/<name>/`.
  `.agents/skills/<name>` is a symlink to it, and `.claude/skills/<name>` is a symlink
  to `.agents/skills/<name>`.
- When you add a skill, add its symlinks too.

## Harness skills

`harness-scaffolding-setup` sets up a project so that several harnesses can work in it
together. Each `harness-scaffolding-<id>` skill does the same for one harness. The other skills support them by recording how each vendor's harness is
laid out, and tracking what changes.

- **Share what can be shared.** Instructions live once in `AGENTS.md`, skills in
  `.agents/skills/` and portable agents in `.agents/agents/`. A harness that does not
  read those places gets symlinks to them, never copies.
- **Isolate the rest.** Hooks, policies, commands and agents with vendor-specific
  fields go in the harness's own files.

| Skill | Purpose | User can invoke | Agent can invoke |
|---|---|---|---|
| `harness-scaffolding-setup` | Sets up a project for one or more harnesses | Yes | No |
| `harness-snapshot-skill-creator` | Creates a vendor skill from a fetched snapshot | Yes | No |
| `harness-snapshot` | Researches a harness and writes its snapshot | Yes | Yes |
| `harness-snapshot-lib` | Holds the shared scaffold and snapshot scripts | No | No |
| `harness-scaffolding-<id>` (generated) | Sets up projects for one harness, and keeps its snapshot current | Yes | No |

- **`harness-snapshot-skill-creator` is user-invoked only.** Do not start it yourself.
  If a request needs it, ask the user to run
  `/harness-snapshot-skill-creator <vendor>`. Keep `disable-model-invocation: true` in
  its frontmatter.
- **`harness-scaffolding-setup` is user-invoked only.** Do not start it yourself. If a
  request needs it, ask the user to run `/harness-scaffolding-setup`. The vendor skills
  read its `SKILL.md` by path. Keep `disable-model-invocation: true` in its frontmatter.
- **`harness-scaffolding-<id>` skills are user-invoked only.** Do not start them yourself.
  If a request needs one, ask the user to run `/harness-scaffolding-<id>`. Keep
  `disable-model-invocation: true` in their frontmatter.
- **`harness-snapshot` is invoked, not autoloaded.** Invoke it explicitly when a step
  calls for it. Do not set `disable-model-invocation` on it: the creator and the vendor
  skills need to invoke it.
- **`harness-snapshot-lib` is never loaded or invoked as a skill.** Run its
  `scripts/snapshot.py` and `scripts/scaffold.py` by path. Keep `disable-model-invocation: true` and
  `user-invocable: false` in its frontmatter.
