# Phase 6 · Scene production

**Status — planned.** One implementation PR after [Phase 5](PHASE-5.md). The [integration roadmap](INTEGRATION-PLAN.md#6-scene-production) tracks delivery. This document defines proposed behavior.

A writer should be able to open any planned frame, see everything that determines the image in one place, produce a prompt from the Phase 4 shot brief, render alternate takes with approved masters and choose the one that appears in Reader. Editing a prompt or a binding never loses an existing image.

## The phone workflow

1. Open **Scenes → Editor**. The frame header shows ID, chapter, passage excerpt and the insertion marker in context. Panels collapse in this order: Brief, References, Prompt, Render, Takes.
2. **Brief** shows cast, location, wardrobe, props, framing, camera, lighting and each visible person's expression and gaze from the Phase 4 plan. Edits save to the frame's brief with manual provenance.
3. **References** lists `@image1…n` thumbnails from approved Phase 5 masters. **Resolve plan** turns planned dependencies into attached inputs when masters exist and lists the rest as missing with a link to Assets. Reorder with Move up and Move down. Slots renumber contiguously. Duplicate digests are removed. When the plan asks for the previous frame, attach its selected take last.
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
| `inputs[]` | Existing slot, asset and role. Add the master digest used and a `previous` flag for prior-frame input. |
| `render` | Image profile overrides: provider, model, aspect, resolution and provider-specific options |
| `takes[]` | Existing takes. Add prompt version, input digests, settings, job or upload, and reported cost. |
| `review` | Flags such as `reference-updated`, `prompt-changed-since-master` and `anchor-moved` |

## Provider adapters

- Keep SpicyAPI with Seedream 5.5 as the default and NanoGPT as configured today.
- Define a custom image adapter contract in TOOLS.md: HTTPS endpoint, request with prompt, ordered reference images, aspect ratio and resolution, and a response with either an image or a task ID for polling. Use the existing custom endpoint profiles and credential storage.
- Flag provider limits for reference count, size and aspect before submission. Never truncate silently.

## Revision safety

- Changing the prompt, bindings or settings never removes takes or the master. It sets `prompt-changed-since-master` until a new master is selected.
- Split, merge and move reuse planner ID allocation and undo snapshots. Takes stay with the frame they were rendered for. Merge keeps both frames' takes and history.
- Locked, approved or pinned frames require an explicit unlock before structural edits.
- A completed job targets a frame by ID. If that frame was split or merged, the take goes to the frame that inherited the ID, and the result is flagged.

## Acceptance checklist

- [ ] Produce three synthetic frames from brief to selected master with fake providers. Verify prompt provenance, input order, deduplication, previous-frame input and recorded takes.
- [ ] Draft and rewrite prompts, change bindings and settings, and verify existing takes and masters survive every change.
- [ ] Split, merge and move frames with takes and approvals. Verify IDs, undo, Reader positions and history.
- [ ] Exercise the custom adapter with a local HTTPS fixture: direct image, polled task, error and limit violation.
- [ ] Reject expression or gaze bindings, unresolved `@image` tags and missing masters before any request.
- [ ] Test at 320, 360, 390 and 412 CSS pixels, desktop and offline after reload.
- [ ] Update the roadmap, README, START-HERE and TOOLS. Bump the service-worker cache. Run all repository checks with synthetic fixtures, verify CI and confirm the merged result on main before marking Phase 6 delivered.
