# Phase 5 · Reference workspace

**Status — merged in [PR #21](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/21).** One implementation PR after [Phase 1B](PHASE-1B.md) and before [Phase 6](PHASE-6.md). The [integration roadmap](INTEGRATION-PLAN.md#5-reference-workspace) tracks delivery. This document defines the behavior. The README checks pass on main at `037cdb2`. Debian PRoot testing remains before Phase 5 is marked delivered.

A writer should be able to turn the 3C reference plan into approved masters for every recurring character, wardrobe, location and object, generate or upload alternatives, compare them on a phone and lock the one that scenes should use. A dependent reference must build on an approved master, never on a guess.

## The phone workflow

1. Open **Assets → Reference images**. The list follows the existing reference plan order: priority, then character, wardrobe, location and object. Each row shows purpose, framing, mentions, linked records, master thumbnail, take count, lock and readiness.
2. Expand a row to see the source evidence for appearance, physique, wardrobe and alternate looks, the dependencies and the scenes that bind it. **Draft prompt** uses the text profile to write an editable prompt from that evidence. Manual editing is always available.
3. **Generate reference** submits one job with the edited prompt, the framing preset and the approved masters it depends on. **Upload take** adds an external image. Both add a take. Neither replaces the master.
4. **Compare takes** reuses the History comparison. **Select master** sets the master. **Lock** prevents later selection changes until unlocked. **Record approval** adds a dated human decision. No action approves anything implicitly.
5. **Where used** lists frames that bind the reference. When any master changes, including an unlocked one, those frames are flagged **Reference updated · review** in Scenes. Their own takes and masters are untouched.
6. Assets that are not in the plan remain as manual references with the same take, master and lock controls.

## Reference record

Extend each asset in `project.assets`. Keep vns/1 backward compatible. An existing asset becomes a reference with one take that is also its master. Confirm exact field names against the merged schema before coding.

| Field | Meaning |
| --- | --- |
| `id`, `label` | Existing asset identity and display name |
| `need` | Reference plan ID such as `REQ-C001-FACE`, or null for manual references |
| `records` | Linked production record IDs. Index assets by unique need ID across planning, reanalysis and restore. For characters, migrate and mirror `record.reference.asset` only for the face. Build and look links never overwrite it. Keep the legacy link for single-need records. |
| `purpose`, `framing`, `role` | From the plan: facial master, build, wardrobe, location plate or recurring object |
| `look` | Optional alternate look name, such as a later disguise or injury, scoped by timeline and story range |
| `lighting`, `angle` | Optional capture notes for prompts |
| `prompt` | Editable text with provenance (manual, drafted job ID) |
| `depends` | Reference IDs whose masters are required inputs, in order |
| `takes[]` | `version`, image digest, `job` or `upload`, reported cost, submitted input digests, created time |
| `master`, `selected`, `locked` | Current master image and version. Lock blocks Select master. |
| `decisions[]` | Dated select, lock, unlock and approval entries |

## Dependency rules

| Reference | Required inputs, in slot order |
| --- | --- |
| Facial master | None. Head and bare shoulders. |
| Build | Facial master of the same character as @image1. Knees-up. |
| Wardrobe | Wearer's facial master, then build. Knees-up. |
| Alternate look | Base facial master, then the base build. |
| Location plate, object | None unless the user binds one. |

- **Generate reference** is disabled until every required dependency has a selected master and a human approval matching its asset ID, take version and digest. Show the first missing or unapproved dependency. Recheck the exact selection and decision on the server before sending. A replacement inherits no approval.
- Use the master's digest at submission time. Record it in the take so a later master change is visible.
- Never bind expression or gaze. Keep the existing `@image` tag validation and the ten-reference limit.
- Submitting uses the existing `/api/jobs` route, task `references`, with the reference ID as the target. The completed job adds a take to that reference instead of creating a new asset. Keep duplicate-job protection by job ID.

## Revision safety

- Taking, selecting, locking and approving are project edits saved with the normal revision check. A stale tab must reload before changing a master.
- Deleting a take is not offered. A reference with no bindings can be archived and restored.
- Changing a master never rewrites frame prompts, inputs, takes or masters. Frames record the master digest they used. Phase 6 shows the difference.
- Reanalysis and merges from 3C keep the reference link and takes of the surviving record.

## Acceptance checklist

- [x] Build masters for a synthetic cast with two characters, a wardrobe change, an alternate look, a location and a recurring object. Verify plan order, dependency blocking and slot order of submitted inputs.
- [x] Verify generated and uploaded takes, comparison, master selection, lock and unlock, approvals and reported costs. Confirm no action selects or approves implicitly.
- [ ] Link face and build independently, reanalyze, export and restore. Verify the legacy character link still resolves to the face. Block selection without approval and a replacement between preview and send. Accept only approval of the current take. Face and build stay independent on this branch, export keeps both, and the server rejects a stale or unapproved dependency before a provider call. A full reanalysis run is not a new fixture here: 3C adopt still keeps `reference.asset`, and takes stay on the asset.
- [x] Replace an unlocked master used by three frames. Repeat with a locked master after verifying replacement fails until unlock. Verify the frames are flagged and their own data is unchanged.
- [x] Open a pre-Phase 5 project and confirm each asset becomes a usable reference. Export and restore with takes and decisions intact.
- [x] Use fake providers for prompt drafting and image jobs. Test failures, duplicate results and stale settings.
- [x] Test at 320, 360, 390 and 412 CSS pixels, desktop and offline after reload. Reading and comparing work offline. Generation needs the server.
- [ ] Update the roadmap, README, START-HERE and TOOLS. Bump the service-worker cache. Run all repository checks with synthetic fixtures, verify CI and confirm the merged result on main before marking Phase 5 delivered. Guides and cache 26 are in this branch. CI and verification on main remain.
