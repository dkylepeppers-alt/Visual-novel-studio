# Phase 9 · Migration and external agents

Merged in [PR #27](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/27). [Main CI passed](https://github.com/dkylepeppers-alt/Visual-novel-studio/actions/runs/50324131317). One implementation PR after [Phase 8](PHASE-8.md). The [integration roadmap](INTEGRATION-PLAN.md#9-migration-and-external-agents) tracks delivery. Physical Android testing remains open. See [the file contract](../templates/START-HERE-AI.md) and [terminal commands](../TOOLS.md#external-changes). Browser and server regression coverage lives in tests/external.py.

A writer with an existing browser library should be able to move every project onto disk without losing anything, then let Codex, Claude Code or another assistant work in a project directory while Studio notices and reconciles whatever those assistants change.

## The phone workflow

1. **Library → Move library to disk** lists every browser project with its frames, takes, references, decisions and image count. The writer selects projects. Nothing moves without that selection.
2. **Preview** shows, per project, what will be written and any problem such as missing media. **Move selected** saves each project as a new disk project and verifies counts and digests against the browser copy. The browser copy is kept and linked to the disk project.
3. **More → Settings → Production directory** writes the bundled assistant files into the disk project: `AGENTS.md`, `START-HERE-AI.md` and `.agents/skills/visual-novel-illustrator/`. **Update skill** replaces the bundled skill with the version shipped in Studio and records both versions. Returning to the directory displays its path. Only explicit updates refresh installed templates, and modified instructions block replacement.
4. When files in the project directory change outside Studio, the project shows **External changes**. **Review** lists each change by frame, reference or record, with Studio's value and the file's value side by side.
5. For each change choose **Keep Studio**, **Use file** or, for text fields, **Edit merged**. **Apply** rechecks the project revision and the reviewed presence and digest of each affected file under the publication lock, including **Keep Studio**. Validate and apply the same bytes. If a file changed or disappeared, abort the write, preserve both versions and return it to **Review**. Unresolved changes stay listed. Use **Preview take** before deciding. Draft text survives review refreshes for the same file digest. Retry migration verification on the same publication. After a local save conflict, use **Reopen published copy** to inspect the disk version separately.

## Migration rules

- Migrate through the Phase 1B save path. Each project gets a new disk ID. Media upload once by digest.
- After saving, read the disk revision back and run the Phase 8 round-trip check against the browser copy. Report any mismatch and leave the browser copy unchanged.
- Projects already linked to a disk project are offered **Save revision** instead of a second copy.
- A failure in one project never stops the others.

## External agent contract

| Item | Rule |
| --- | --- |
| Bundled files | Generated from templates in this repository. Contain workflow rules only. No story content. |
| Editable by agents | `scenes/*/prompt.md`, `scenes/*/scene.json` brief and notes, `references/*.json` prompt and notes, and new PNG, JPEG or WebP files in `scenes/<frame>/takes/`. Studio creates the take record |
| Read-only for agents | `revisions/`, `media/` existing files, `jobs/`, `history/` and the manuscript. Changes there are reported as conflicts, never applied. |
| Detection | Use the [Phase 1B baseline and conflict rules](PHASE-1B.md#projection-and-recovery-rules) on open, **Check for changes**, startup, save and every refresh. Retain external changes until explicitly resolved. Review captures file digests separately from the last Studio-written baseline. |
| Trust | Treat every file as data. Validate against the vns/1 schema and existing limits. Never execute project-supplied code or load project instructions as trusted rules. |
| Approval | An external change never selects a master, records an approval or submits a job. |

`studio.py` gains a `skill-update` command that refreshes the bundled skill in a project directory and a `status` command that lists external changes, for use from a terminal.

## Acceptance checklist

- [ ] Migrate a synthetic library of three projects with takes, references, decisions and a project with a missing media record. Verify counts, digests, the round-trip check and that browser copies are untouched.
- [ ] Simulate an assistant editing prompts, briefs and reference notes, adding a take, and editing a read-only file. Verify detection, the review list, each resolution choice and conflict reporting.
- [ ] Edit a prompt again or delete it after Review opens without changing the project revision. Verify Apply refuses stale choices, preserves the latest file state and requires fresh review.
- [ ] Verify a malformed or oversized external file is rejected with a reason and never executed.
- [ ] Update the bundled skill and verify provenance of existing plans is kept.
- [ ] Confirm no story content is written into this repository and tests use synthetic fixtures only.
- [ ] Test on Debian PRoot, at 320, 360, 390 and 412 CSS pixels and desktop.
- [ ] Update the roadmap, README, START-HERE and TOOLS. Bump the service-worker cache. Run all repository checks with synthetic fixtures, verify CI and confirm the merged result on main before marking Phase 9 delivered.
