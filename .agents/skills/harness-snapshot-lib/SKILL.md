---
name: harness-snapshot-lib
description: Reference-only files shared by harness-snapshot-skill-creator and the vendor skills it generates. Not for direct use.
disable-model-invocation: true
user-invocable: false
---

# Harness snapshot library

This skill is never loaded or invoked. Other skills run its scripts by path:
`python3 <their folder>/../harness-snapshot-lib/scripts/<script> <command>`.

The scripts need Python 3.9 or later and no packages.

## snapshot.py

It reads the
snapshot shape from the template in the sibling `harness-snapshot` skill, so a
key added there is checked here without a change.

| Command | Result |
|---|---|
| `validate FILE [--against CURRENT] [--profile PROFILE]` | Prints findings. Changes nothing. |
| `show FILE PART` | Prints one part of a snapshot, such as `faculties.hooks`. |
| `fields SCHEMA_URL` | Prints a published JSON Schema's properties in the form `formats` uses. |
| `compare OLD NEW [--json]` | Prints the differences. Changes nothing. |
| `accept CANDIDATE CURRENT [--profile PROFILE] [--reason TEXT]` | Validates, archives `CURRENT`, logs the differences, replaces `CURRENT` and refreshes the profile. |

`validate` and `accept` open the cited pages and published schemas. `--offline` skips
that. Snapshots with different `schema_version` values are never compared: `accept`
archives the old one and logs the format change.

| Finding | Effect on `accept` |
|---|---|
| `error` | Blocks |
| `review` | Blocks unless `--reason` says how it was checked |
| `warning` | Reported only |

Exit codes: `0` success, `1` blocked by findings, `2` unusable input.

`accept` writes next to `CURRENT`: `<id>.changelog.md`, and the replaced snapshot
in `history/<id>/`.

## scaffold.py

Sets up a project from one or more vendor profiles. Shared files stay in `AGENTS.md`,
`.agents/skills` and `.agents/agents`. A harness that does not read those places gets
relative symlinks in its own folder.

| Command | Result |
|---|---|
| `plan --harness ID [--root DIR]` | Prints what `apply` would do. Changes nothing. |
| `apply --harness ID [--root DIR] [--share KIND/NAME]` | Creates what is missing. Never overwrites or deletes. |

`--harness` and `--share` are repeatable. `--profile PROFILE` takes a profile by path
instead of by id. `--share` moves a skill or agent from a
harness's own folder to `.agents` and links it back.

| State | Meaning |
|---|---|
| `todo`, `done` | A change to make, or made |
| `ok` | The harness already reads the shared file |
| `isolated` | Belongs to the harness, so it is not linked |
| `conflict` | Needs a person: a second copy, a broken link or a link that leaves the project |
| `note` | Worth checking |

Exit codes: `0` success, `1` conflicts found, `2` unusable input.
