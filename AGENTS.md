# LDE-agent-skill-scaffolding

## Skill locations

- Edit skills in `.agents/skills/<name>/`. `.claude/skills/<name>` is a symlink to it.
- Exception: edit generated `harness-scaffolding-<id>` skills in `faculties/skills/<name>/`.
  `.agents/skills/<name>` is a symlink to it, and `.claude/skills/<name>` is a symlink
  to `.agents/skills/<name>`.
- When you add a skill, add its symlinks too.

## Harness snapshot skills

These skills record how an LLM vendor's agent harness is laid out, and track what
changes.

| Skill | Purpose | User can invoke | Agent can invoke |
|---|---|---|---|
| `harness-snapshot-skill-creator` | Creates a vendor skill from a fetched snapshot | Yes | No |
| `harness-snapshot` | Researches a harness and writes its snapshot | Yes | Yes |
| `harness-snapshot-lib` | Holds the shared validate, compare and accept script | No | No |
| `harness-scaffolding-<id>` (generated) | Keeps one vendor's snapshot current | Yes | No |

- **`harness-snapshot-skill-creator` is user-invoked only.** Do not start it yourself.
  If a request needs it, ask the user to run
  `/harness-snapshot-skill-creator <vendor>`. Keep `disable-model-invocation: true` in
  its frontmatter.
- **`harness-scaffolding-<id>` skills are user-invoked only.** Do not start them yourself.
  If a request needs one, ask the user to run `/harness-scaffolding-<id>`. Keep
  `disable-model-invocation: true` in their frontmatter.
- **`harness-snapshot` is invoked, not autoloaded.** Invoke it explicitly when a step
  calls for it. Do not set `disable-model-invocation` on it: the creator and the vendor
  skills need to invoke it.
- **`harness-snapshot-lib` is never loaded or invoked as a skill.** Run its
  `scripts/snapshot.py` by path. Keep `disable-model-invocation: true` and
  `user-invocable: false` in its frontmatter.
