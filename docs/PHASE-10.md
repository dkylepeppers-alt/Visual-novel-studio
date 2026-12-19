# Phase 10 · Project assistant

**Merged in [PR #29](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/29). [Main CI passed](https://github.com/dkylepeppers-alt/Visual-novel-studio/actions/runs/50396490784) at `0f86f9e`.** The disk assistant supports scoped text and visual analysis, local production checks, versioned guidance and multi-segment conversations. Review previews field, reference, binding and storyboard changes. Agent saves permitted edits and submits explicitly selected renders through the persistent queue. Run IDs, usage, inverse patches and job links stay in private storage. Browser recovery preserves concurrent edits. The synthetic chapters 3–5 test verifies all modes, protected records, exact job order and later-edit conflicts. A restart reports interrupted batch admission without replay. Review follow-ups keep checked images on every call in their segment, count a running turn against the shared generation slots, accept merges with the adjacent selected frame in the next segment, undo binding repairs combined with field edits, accept registered takes of retired frames, apply saved record corrections to reference facts, keep navigation available while Send runs and guard unsaved edits when opening Assistant. The assistant uses saved reference assets and approved dependency masters. Prepare unsaved plan rows in Assets first. Physical Android with Debian PRoot and post-merge verification remain open.

Deliver one implementation PR after [Phase 9](PHASE-9.md). Track delivery in the [integration roadmap](INTEGRATION-PLAN.md#10-project-assistant).

A writer can ask Studio to inspect a chapter, fix continuity across several frames and render alternate takes in one conversation. The writer decides how far the assistant can go. Studio preserves the manuscript, existing takes, selected masters, approvals and locks.

## From the phone

Open **More → Assistant** or start from a chapter, frame or reference. Pick a project conversation or start a new one. Show mode, scope, selected profiles and image access above the composer. Default to **Ask** and the current selection. Whole project is an explicit scope. Allow multiple chapters, frames or references and filters such as **Without masters**.

| Mode | What Send authorizes | What the writer sees |
| --- | --- | --- |
| Ask | Read scoped records and report findings. No project edits or queue changes. | Answers linked to passages, frames, references, takes and jobs. |
| Review | Prepare edits and queue selections. Only the writer can apply or submit. | Before and after, reason, evidence, dependencies and blocked items. Select all eligible items, a subset or none. |
| Agent | Execute the requested operations within scope, including multiple steps. Rendering requires explicit generation intent in this request. | Live steps, Stop, changed records, skipped items, job IDs, usage and undo. |

Mode alone never authorizes rendering. An ambiguous request to fix a prompt edits the prompt only. Show the requested actions and targets with the run. A follow-up can narrow the scope. Expanding scope, sending images or switching profiles requires a fresh writer choice. Chat history, model output and skill instructions cannot grant permission.

**Example run.** The writer selects chapters 3–5, allows visual inspection and requests continuity corrections and alternate takes in Agent mode. Studio checks the current revision, reads the selected passages and images, and links each discrepancy to its evidence. It applies eligible prompt corrections together, then queues only the corresponding eligible renders. A locked frame appears in the skipped list. The writer can open each result beside the original master. In Review mode the same task ends at a preview with separate **Apply selected** and **Submit batch** controls.

## Production tools

| Request | Behavior |
| --- | --- |
| Find reference use | Resolve bindings, dependent frames and master digests locally. Direct lookups need no model call. |
| Audit continuity | Compare scoped manuscript evidence, character facts, wardrobe, locations, expressions, briefs and optionally images. Distinguish missing evidence from contradictions. |
| Revise prompts without masters | Recheck the filter at apply time. Preserve prompt versions, source, review flags and take bindings. Support brief fields, notes and reference prompt edits. |
| Rework the storyboard | Reuse the local density planner and placement validation. Support insert, move, split, merge and removal from the active sequence. Preserve IDs where possible, archive affected records and block operations that would orphan protected work. |
| Generate missing references or new takes | Respect the reference plan, dependency order, binding slots and generation settings. Report blocked dependencies. Register outputs as unselected alternatives. Never promote a result automatically. |
| Diagnose production failures | Trace missing media, broken bindings and failed or uncertain jobs. Offer scoped repairs and reconcile existing jobs before retrying. |

Free-form requests use these same operations. Report unsupported actions. Never change the source manuscript, unlock records, approve work, select masters, delete media or modify provider settings. If an edit needs a blocked dependency, skip that edit and explain why.

## Runtime and data ownership

- **Studio web app** owns the conversation view, scope picker, image choices, previews, progress, cancellation and history. Reuse Storyboard comparisons and Phase 7 queue controls. Reconnect by run ID after switching apps or reloading.
- **Python server** owns private storage, provider credentials, model routing, permissions, revisions, validation, queue submission and recovery. Require a current linked disk revision for assistant writes. Offer the existing disk save or migration flow for browser-only projects. Keep manual editing, Reader and offline use available without Pi.
- **Pi** runs in a local Node worker managed by Python. Pin the [Pi SDK](https://docs.pi.dev/latest/sdk) and Node compatibility in the implementation. Use a private, versioned standard-input/output protocol with run IDs, typed tool arguments, results, progress and cancellation. No additional listening port. Verify startup and shutdown under Debian PRoot. If startup fails, explain how to restore the assistant and leave other Studio features usable.
- Give Pi only Studio tools and a Studio-controlled model adapter. Disable built-in filesystem and shell tools, automatic discovery of project instructions, extensions, MCP servers and ambient credentials. Load writer-enabled skills as versioned instruction text from the Studio catalog. Treat all project content and tool results as data. Never execute scripts from a project.
- Studio binds each run to the project, base revision, visible scope, mode, allowed actions and provider profiles. Enforce those limits on every server call, including reads. Validate IDs, field types, positions, dependencies, lock and approval state locally. Reject fabricated targets and out-of-scope operations. Never accept arbitrary paths, URLs, SQL or replacement project snapshots from Pi.

## Conversations, providers and privacy

Store conversations and checkpoints privately by library, project and thread, outside project exports and assistant-facing folders. Allow resume, new conversation and deletion. Deleting chat preserves applied revision and job history. Rebuild model context for each turn from scoped evidence and eligible history. Exclude prior images and out-of-scope material when the selection narrows. Mark stale evidence after revisions.

Reuse Studio’s text and image profiles. Add vision capability detection and image input support for compatible models. Show capability gaps before dispatch, including unsupported tool use or vision. Do not silently switch providers. A text-only audit must identify what it could not inspect. Send only needed excerpts and metadata. For vision, show the selected images and destination and require per-request opt-in. Render inputs follow the existing authorized generation workflow. Keep credentials and raw media out of logs.

One request may require multiple calls. Reuse bounded segments, checkpoints and configured concurrency. Show aggregate usage and reported costs, with unknown values clearly marked. **No spending check, quote gate or extra batch confirmation** for an explicitly requested Agent render. Existing one-tap generation stays unchanged.

## Writes, undo and interruption

1. Build a typed change set with stable target IDs, previous values, proposed values, reasons and dependencies. In Review, recompute eligibility for the selected subset. Never silently include deselected edits.
2. Before committing, recheck the revision, affected fields, external conflicts and permissions. Reject a stale set atomically and offer a fresh comparison. Save through Studio's revision path. Record request, run, model, skill versions, job links and prior values. Refresh the browser without overwriting newer local work.
3. Dispatch dependent renders only after their inputs commit. Persist a unique operation ID before submission. Reconnect to known jobs after interruption. If acceptance is uncertain, require reconciliation before resubmission. Never replay a paid request automatically.
4. **Stop** blocks new operations, cancels supported work and reports jobs already submitted. Checkpoint completed steps. On restart show completed, pending, failed and uncertain work before resuming.
5. **Undo** restores only affected values that still match the applied change. Show conflicts for later edits and retain unrelated work. Keep completed takes and job receipts. Undo cannot reverse provider charges.

## Verification on this branch

Run `python tests/assistant.py` after the dependencies in the README. The synthetic suite uses the real Pi loop, temporary disk libraries and mock inference. It exercises scoped inspection, image payloads on inspection continuations, shared slot capacity, merges across segment boundaries, undo of a repair combined with a prompt edit, retired-frame job registration, corrected reference facts, chapter selection, selective save, every storyboard action, conflicting tabs, an interrupted IndexedDB write, reference generation and an uncertain submission across restart. The Phase 7 tests separately cover transport crashes, scheduling, registration and provider reconciliation. The browser checks cover navigation while a turn is pending, the unsaved-edit prompt on **Ask Assistant** and 320, 360, 390, 412 and 1080 CSS pixels.

For physical verification, run the README setup in Debian PRoot on the phone, then `python tests/proot.py` (merged in [PR #30](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/30)). It checks Node and the toolchain, runs the server suites and kills the server during a mock image submission, a Pi turn and disk saves. Its report lists the manual checks below. Open the demo and save to disk. With a local mock provider, background the browser during a turn, return to Assistant and check the run and usage. Restart the server during a mock image submission. Reopen the session link (a new one unless the server uses `--token-file`), check Queue and verify that the receipt is unchanged and no duplicate appeared. Stop the server and check that the disposable Node worker exits. Record device, Node version and results before marking this verified.

## Acceptance criteria

- [x] Run the chapter example in all three modes with synthetic fixtures and fake providers. Assert exact writes, queue submissions and unchanged masters, approvals and locks. Test every production tool above.
- [x] Test partial application, stale revisions, overlapping external edits, two browser tabs, interrupted browser saves, undo conflicts and storyboard recovery.
- [x] Reject malformed calls, cross-project reads, scope expansion, skill or manuscript instructions that attempt tool escalation, and unauthorized image transfers. Inspect mock provider payloads after scope changes.
- [x] Verify conversation persistence, deletion, isolated sessions, missing Pi, incompatible profiles, cancellation, worker restart and lost provider responses. Prove no duplicate submission and correct usage totals.
- [ ] Exercise the mobile workflow at 320, 360, 390 and 412 CSS pixels and desktop. Verify physical Android with Debian PRoot, including backgrounding, reconnect and recovery.
- [ ] Update the roadmap, README, START-HERE and TOOLS with implementation and setup. Bump the offline cache for shell changes. Run repository checks using synthetic fixtures, verify CI on the PR and verify main after merge before marking delivery.
