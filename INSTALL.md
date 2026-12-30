# Install the harness scaffolding skills

This installs the skills in [`faculties/skills/`](faculties/skills):

| Skill | Use it to |
|---|---|
| `harness-scaffolding-setup` | Set up a project for several harnesses at once |
| `harness-scaffolding-<id>` | Set up a project for one harness, ask how it works, or refresh its snapshot |

`<id>` is `antigravity`, `claude-code`, `codex`, `github-copilot`, `grok-bot`,
`grok-build`, `microsoft-365-copilot` or `muse-code`.

You need Git, Python 3.9 or later, and macOS or Linux. The commands work in bash and zsh.

**Do not copy a skill folder on its own.** The skills use scripts in `.agents/skills/` and
data in `harness-snapshots/`, so they need the rest of this repository.

## 1. Clone the repository

Choose a permanent place. If you move or delete the clone, installed links stop working.

```bash
REPO="$HOME/LDE-agent-skill-scaffolding"
git clone https://github.com/carlosmarte/LDE-agent-skill-scaffolding "$REPO"
```

If you already have a clone, set `REPO` to its absolute path instead.

## 2. Choose how to install

| Option | Skills are available | Choose it if |
|---|---|---|
| [A. No install](#a-no-install) | Only when you start the harness in the clone | You want to try them, or use them rarely |
| [B. For your user](#b-for-your-user) | In every project | You set up projects often (recommended) |
| [C. In one project](#c-in-one-project) | In that project, for everyone who clones it | Your team should have them in the repository |

### A. No install

Start your harness in the clone. The skills are already linked there, and you can give
them the path of any other project.

```bash
cd "$REPO" && claude
```

### B. For your user

Set `DEST` to the folder your harness reads:

| Harness | `DEST` |
|---|---|
| Claude Code | `$HOME/.claude/skills` |
| Codex, GitHub Copilot, Grok Build, Antigravity, Muse Code | `$HOME/.agents/skills` |

Then link the skills. Anything that already exists is skipped, never replaced. To
use both folders, run this once for each.

```bash
DEST="$HOME/.claude/skills"

mkdir -p "$DEST"
for skill in "$REPO"/faculties/skills/*; do
  link="$DEST/$(basename "$skill")"
  if [ -e "$link" ] || [ -L "$link" ]; then
    echo "skipped, already exists: $link"
  else
    ln -s "$skill" "$link" && echo "linked: $link"
  fi
done
```

To install only some skills, name them in the loop in place of the `*`, such as
`"$REPO"/faculties/skills/harness-scaffolding-{setup,codex}`.

### C. In one project

This copies the skills, their scripts and the snapshots into the project, so they can be
committed. It stops if the project already has any of them.

```bash
PROJECT="/absolute/path/to/your/project"

if find "$PROJECT/" "$PROJECT/.agents/skills/" -mindepth 1 -maxdepth 1 \
    \( -name 'harness-snapshot*' -o -name 'harness-scaffolding-*' \) 2>/dev/null | grep .; then
  echo "stopped: the project already has the files above"
else
  mkdir -p "$PROJECT/.agents/skills"
  cp -RL "$REPO"/.agents/skills/harness-* "$PROJECT/.agents/skills/"
  cp -R "$REPO/harness-snapshots" "$PROJECT/"
fi
```

Then set up the project for the harnesses it uses. `plan` shows what would change, and
`apply` does it, including the links that Claude Code needs:

```bash
cd "$PROJECT"
python3 .agents/skills/harness-snapshot-lib/scripts/scaffold.py plan --harness claude-code --harness codex
python3 .agents/skills/harness-snapshot-lib/scripts/scaffold.py apply --harness claude-code --harness codex
```

This also writes a starter `AGENTS.md` if the project has no instruction files.

## 3. Check the install

Check that the script runs. This changes nothing:

```bash
python3 "$REPO/.agents/skills/harness-snapshot-lib/scripts/scaffold.py" plan --harness claude-code --root "$REPO"
```

It must list no `todo` and no `conflict`. Then start a new session in your harness and
run the setup skill by name:

```text
/harness-scaffolding-setup set up /absolute/path/to/project for claude-code and codex
```

In Codex, type `$harness-scaffolding-setup` instead.

## Good to know

- **The skills are meant to start only when you ask.** They set
  `disable-model-invocation: true`, but Codex and Antigravity do not document that field
  for these skills and may start them on their own. With those two, prefer option A, or
  install only the skills you use.
- **Grok Bot and Microsoft 365 Copilot cannot run these skills from a folder.** Their
  `harness-scaffolding-<id>` skills run in another harness and answer questions about them.
- **Refreshing a snapshot changes files in the clone** (options A and B) or in the project
  (option C).

## Update

- **Options A and B:** `git -C "$REPO" pull`. Links pick up the changes. Run the loop in
  option B again to link new skills.
- **Option C:** uninstall, then install again. Commit first, because this discards
  changes you made to the copied files.

## Uninstall

**Option B** removes only links that lead to this clone. Set `DEST` as you did to install:

```bash
for link in "$DEST"/harness-scaffolding-*; do
  if [ -L "$link" ]; then
    case "$(readlink "$link")" in
      "$REPO"/faculties/skills/*) rm "$link" && echo "removed: $link" ;;
    esac
  fi
done
```

You can then delete the clone.

**Option C:** in the project, delete `harness-snapshots/`, and the `harness-snapshot*` and
`harness-scaffolding-*` entries in `.agents/skills/` and `.claude/skills/`. Keep
`AGENTS.md` and everything else: they belong to the project.
