---
name: harness-scaffolding-muse-code
description: "Set up a new or existing project for Muse Code (Meta): share instructions, skills and agents from the open standard .agents folder through symlinks, and keep what cannot be shared in Muse Code's own files. Also refreshes, validates and compares the Muse Code harness snapshot, and answers how Muse Code is structured and where it loads instructions, skills, commands, agents, hooks, policies or memory from. Has Muse Code's official doc URLs and paths built in. Run only when the user invokes it by name."
disable-model-invocation: true
---

# Muse Code harness scaffolding

Set up projects for Muse Code so that it shares skills, agents and instructions with
other harnesses instead of duplicating them. To know where Muse Code looks, keep
`harness-snapshots/muse-code.json` true to Meta's current docs, and log what
changed.

| The user wants to | Go to |
|---|---|
| Set up a new or existing project, or link or share its skills | [Scaffolding a project](#scaffolding-a-project) |
| Know how Muse Code works | [Answering a question](#answering-a-question) |
| Update the snapshot | [Refreshing](#refreshing) |

If the user gave no task, ask which one they want.

For refreshing, this skill extends `harness-snapshot`, which defines the research process, the file
format and the recording rules. That skill is not loaded automatically: the first
refresh step invokes it. This skill supplies its inputs and adds validation,
comparison and logging.

[assets/profile.json](assets/profile.json) holds the doc URLs, schema URLs, paths and
vendor terms from the last accepted snapshot. Use it to know where to look, never as
evidence: record only what the pages say now. Scripts maintain it, so do not edit
it.

`<skill>` below is this skill's folder. Run commands from the root of the repository that
holds this skill, which has `.agents/` and `harness-snapshots/`. That may not be the
current project: if the skill is installed as a symlink, follow the link, for example
with `git -C <skill> rev-parse --show-toplevel`.

`harness-snapshot-lib` holds the shared scripts. It is never loaded or invoked as a
skill: run its scripts by path, as shown below. If a script is missing, stop and
say so.

## Scaffolding a project

`harness-scaffolding-setup` holds the procedure for every harness. Only the user can
invoke it, so read `.agents/skills/harness-scaffolding-setup/SKILL.md` in full and follow
it, with `--harness muse-code`. Add a `--harness` for each other harness the project uses.

## Answering a question

If the user only asks how Muse Code works, answer from
`harness-snapshots/muse-code.json` and give its `captured_on` date. Refresh first if the
file is missing or the user needs current facts.

The file is long, so read one part at a time, such as `faculties.hooks` or
`vendor.formats`. Each entry in `formats` gives the properties of one file or payload.

```bash
python3 .agents/skills/harness-snapshot-lib/scripts/snapshot.py show \
  harness-snapshots/muse-code.json faculties.hooks
```

## Refreshing

1. **Invoke the `harness-snapshot` skill** with the skill tool, even if you think you
   know its steps. If it cannot be invoked, read
   `.agents/skills/harness-snapshot/SKILL.md` in full instead. Do not continue without
   it. Then follow it with these inputs:

   | Input | Value |
   |---|---|
   | `target` | Muse Code |
   | `doc_urls` | `doc_urls` in the profile, starting with `docs_root` |
   | `output` | `harness-snapshots/muse-code.next.json` |

   Keep `id` as `muse-code`. Open every URL in the profile, then check the docs index for
   pages it lacks. Fetch the schema of every file and payload again, starting with
   `schema_urls`, and check whether the vendor now publishes schemas for formats whose
   `schema_url` is `null`. Where a fact has not changed, keep the current snapshot's wording
   so that the comparison shows only real changes.

   Some URLs in the profile have a documentation version in their path. Old versions
   stay online, so those pages still load after they go out of date. Before you read
   them, open the same path with `latest` in place of the version. It redirects through
   an HTML page, which scripts do not follow, so read the target from its link. If the
   version changed, use the new one in every such URL.

2. **Run the local checks** in the profile's `local_checks`, if the harness is
   installed. Confirm first that the cited page still documents the command and
   that it only reads. Use the output to spot paths the docs research missed, and
   leave the user's own settings out of the snapshot. Carry `vendor.doc_urls`,
   `vendor.formats` and `vendor.local_checks` over to the candidate, updated to match the docs.

3. **Validate.**

   ```bash
   python3 .agents/skills/harness-snapshot-lib/scripts/snapshot.py validate \
     harness-snapshots/muse-code.next.json \
     --against harness-snapshots/muse-code.json \
     --profile <skill>/assets/profile.json
   ```

   Leave out `--against` if there is no current snapshot. Fix every `error`. A
   `review` item is something the vendor may have changed or the research may have
   missed, such as a removed path, a new docs site or a path the cited page does not
   contain. Reopen the page and settle each one.

4. **Accept.** This validates again, archives the old snapshot, logs the
   differences and updates the profile.

   ```bash
   python3 .agents/skills/harness-snapshot-lib/scripts/snapshot.py accept \
     harness-snapshots/muse-code.next.json harness-snapshots/muse-code.json \
     --profile <skill>/assets/profile.json
   ```

   If `review` items remain, add `--reason "<how you checked them>"`, which goes in
   the log. Do not use it for items you have not checked.

5. **Report** breaking changes first, then other changed facts, then anything not
   found. Say whether reworded text changed the meaning. Link
   `harness-snapshots/muse-code.changelog.md`.

## Comparing

Earlier snapshots are in `harness-snapshots/history/muse-code/`. To compare any two:

```bash
python3 .agents/skills/harness-snapshot-lib/scripts/snapshot.py compare <old> <new>
```

This works between vendors too, though most lines will differ.
