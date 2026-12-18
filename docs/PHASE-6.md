# Phase 6 · Scene production

**Status — merged in [PR #22](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/22).** One implementation PR after [Phase 5](PHASE-5.md). The [integration roadmap](INTEGRATION-PLAN.md#6-scene-production) tracks delivery. This document defines the behavior. The README checks pass on main at `7c8e6aa`. Debian PRoot testing remains before Phase 6 is marked delivered.

A writer should be able to open any planned frame, see everything that determines the image in one place, produce a prompt from the Phase 4 shot brief, render alternate takes with approved masters and choose the one that appears in Reader. Editing a prompt or a binding never loses an existing image.

## The phone workflow

1. Open **Scenes → Editor**. The frame header shows ID, chapter, passage excerpt and the insertion marker in context. Panels collapse in this order: Brief, References, Prompt, Render, Takes.
2. **Brief** shows cast, location, wardrobe, props, framing, camera, lighting and each visible person's expression and gaze from the Phase 4 plan. Edits save to the frame's brief with manual provenance.
3. **References** lists `@image1…n` thumbnails from approved Phase 5 masters. **Resolve plan** turns planned dependencies into attached inputs when the selected takes have matching approvals and lists the rest as missing with a link to Assets. Reorder with Move up and Move down. Slots renumber contiguously. Duplicate digests are removed. For requested continuity, attach the last reliable selected render last, only for blocking, lighting or object positions. Stay in the same continuous scene and timeline. Skip redundant coverage, visible drift and pending master or anchor reviews. Never cross a reset. Describe carried state in text if no reliable input remains.
4. **Prompt** offers **Draft prompt** from the brief and bindings, and **Rewrite** with a typed instruction such as "tighter framing on the envelope". Both use the text profile and return an editable draft. Nothing replaces the prompt until **Use draft**.
5. **Render** shows provider, model, aspect ratio, resolution and other image settings, with the provider's estimate where one exists. **Generate scene** submits one job. **Add external render** uploads a take.
6. **Takes** reuses History: compare, select master and record approval. Selection updates Reader. The previous master stays in takes.
7. Structural edits use the Storyboard tools: **Move anchor** with the planner's placement options, **Split frame** into lettered inserts and **Merge with next** when both share one visible instant. Each structural edit is previewed and undoable.

## Frame contract

Extend the Phase 4 frame. Confirm exact field names against the merged schema before coding.

| Field | Meaning |
| --- | --- |
| `prompt` | Text with provenance: manual, drafted from brief, or rewrite with job ID and instruction |
| `prompts[]` | Earlier prompt versions with time and provenance. Capped history, never pruned below ten. |
| `inputs[]` | Keep slot and role. Accept either a legacy `asset` ID or a `previous` object containing source frame ID, take version and image digest. Require exactly one source. |
| `render` | Image profile overrides: provider, model, aspect, resolution and provider-specific options |
| `takes[]` | Existing takes. Add prompt version, input digests, settings, job or upload, and reported cost. |
| `review` | Flags such as `reference-updated`, `prompt-changed-since-master` and `anchor-moved` |

Update browser and server validators, readiness checks and export/restore together. Resolve assets through the asset list. Resolve previous inputs through the earlier frame and its selected take, verifying eligibility and media digest before use. Reject stale, ambiguous or missing sources before sending. Store immutable source identities on completed takes.

## Provider adapters

- Keep SpicyAPI with Seedream 5.5 as the default and NanoGPT as configured today.
- Define a custom image adapter contract in TOOLS.md: HTTPS endpoint, request with prompt, ordered reference images, aspect ratio and resolution, and a response with either an image or a task ID for polling. Use the existing custom endpoint profiles and credential storage.
- Flag provider limits for reference count, size and aspect before submission. Never truncate silently.

## Revision safety

- Changing the prompt, bindings or settings never removes takes or the master. It sets `prompt-changed-since-master` until a new master is selected.
- Split, merge and move reuse planner ID allocation and undo snapshots. Split and move keep takes on the original ID. Merge keeps the first frame ID and its versions. Allocate fresh local versions for incoming takes and retain each original frame ID and version. Persist the mapping, remap selection links, previous inputs and decisions, keep the surviving master and preserve both histories without transferring approval. Undo restores the original IDs and links.
- Locked, approved or pinned frames require an explicit unlock before structural edits.
- A completed job targets a frame by ID. After a split, flag the result on the frame retaining the ID. Serialize merge with job admission and recheck both IDs at commit. Block merge while either has queued, active, uncertain or unregistered results.

## Review regressions

- Undo a split after adding a take, approving it and editing the prompt. Undo a merge with later takes, preserving their version IDs while separating the copied versions. Restore pins on undo of Unlock.
- Split mid-line and verify the exact excerpts in the editor and draft. Move across scenes and check the destination header. Reject stale previews after switching projects, changing revisions or choosing a different sentence.
- Resolve an unapproved planned master alongside manual references. Preserve manual inputs and keep continuity last. Reject a later reset, a different timeline or a future CLI source. Search asset takes for shared media.
- Verify that edited drafts survive redraws without moving between projects. Treat imported review flags as text. Change a provider override before submission and check that the displayed destination updates before any request.
- Verify explicit Reader anchors, nested merge history, alias reservation and downstream continuity warnings. Require server checks for unknown work. Test terminal failures separately from interrupted downloads and refuse resume on an unverified custom endpoint.

## Acceptance checklist

- [x] Produce three synthetic frames from brief to selected master with fake providers. Verify prompt provenance, input order, deduplication, previous-frame input and recorded takes.
- [x] Draft and rewrite prompts, change bindings and settings, and verify existing takes and masters survive every change.
- [x] Split, merge and move frames with takes and approvals. Merge two frames each with `v1`. Verify selection, approval history, input links, Reader positions and undo. Block merge for a pending job on either frame and verify completion on the original ID.
- [x] Round-trip legacy and previous bindings through both validators. Verify text fallback for resets, drift and pending reviews. Reject a changed take or digest before submission.
- [x] Exercise the custom adapter with a local HTTPS fixture: direct image, polled task, error and limit violation.
- [x] Reject expression or gaze bindings, unresolved `@image` tags and missing masters before any request.
- [x] Test at 320, 360, 390 and 412 CSS pixels, desktop and offline after reload.
- [x] Update the roadmap, README, START-HERE and TOOLS. Bump the service-worker cache. Run all repository checks with synthetic fixtures, verify CI and confirm the merged result on main before marking Phase 6 delivered. Guides and cache 28 shipped in PR #22. CI passed on the merge commit and the README checks pass on main at `7c8e6aa`.
