# Phase 7 · Persistent queue and costs

**Status — merged. Studio tests passed on main at `210a69c`.** One implementation PR after [Phase 6](PHASE-6.md). The [integration roadmap](INTEGRATION-PLAN.md#7-persistent-queue-and-costs) tracks delivery. This document defines the full target. [PR #25](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/25) implements the workflow. The server schedules without a browser. Reopen the same browser project for take registration. Disk revision changes invalidate pending items even if the edit is unrelated. The batch JSON limit is 128 MiB. Physical Debian PRoot testing remains open.

A writer should be able to select many frames or references, submit them together with one deliberate tap, leave the app, and come back to completed takes, clear failures and an honest record of what was charged. Studio must never pay twice for the same image because of a crash or a lost connection.

## The phone workflow

1. In **Scenes → Storyboard** or **Assets → Reference images**, choose **Select** and tick items, or use **Select missing**. A summary shows count, providers and models, the provider estimate where available, and items that cannot run with the reason.
2. **Submit batch** sends the ready items with one tap. Items that are not ready stay out of the batch. There is no spending check, quote gate or second confirmation.
3. **More → Queue** groups jobs by batch. Each job shows state, target, provider, model, reported cost, task ID and timestamps. Batches show progress and totals.
4. **Pause batch** stops sending new items. **Resume** continues in order. **Cancel pending** removes items not yet sent. Items already sent keep running and are reported.
5. A job in **Unknown** state was sent but its outcome is uncertain. **Check provider** queries status where the provider supports it. Otherwise **I checked: ended without charge** or **I checked: charged** records the user's finding. A charge report alone cannot authorize a retry. **Recover result** retrieves the original output without generating another image.
6. **Project jobs** shows reported charges and estimates separately, totaled by project, batch, task and model. A missing report reads "Cost not reported", never zero.

## Job states

| State | Meaning | Allowed actions |
| --- | --- | --- |
| `queued` | In a batch, not sent | Pause, cancel |
| `paused` | Batch paused before sending | Resume, cancel |
| `cancelled` | Removed before sending. No request was made. | None |
| `running` | Request sent or polling | None |
| `unknown` | Sent, outcome uncertain after a crash or connection loss | Check provider, mark checked |
| `complete` | Result registered as a take or delivered to its target | Open result |
| `failed` | Unsent validation failure or confirmed terminal failure with no possible charge | Correct and retry |
| `recoverable` | Request succeeded or incurred a charge but the result was not registered | Recover result where supported, retain receipt otherwise |
| `interrupted` | Stopped poll with a task ID and matching adapter | Resume poll |

On restart, check stored results first. For a running request with a task ID, enter `interrupted` and resume polling through the original SpicyAPI or custom adapter using the recorded task ID and provider profile. Move running jobs without a task ID or saved result to `unknown`. If status cannot be established, including missing adapter support, keep the request `unknown`. Never submit to obtain a new ID.

After download, validation or storage failure preserve the receipt, task ID and any private result. Recover from stored bytes or the original provider result, validate again and register at most one take per job ID. A charged request with no retrievable result keeps its receipt and cannot be retried.

## Receipt contract

The `jobs` migration preserves existing receipts. The effective settings and ordered inputs live under `detail.settings`, `detail.inputs` and `detail.basis`. The normalized cost and quote fields use USD. The separate private pending table holds the request until it finishes or is cancelled.

| Field | Content |
| --- | --- |
| `batch`, `position` | Batch ID and order within it |
| `quote` | Provider estimate before submission, if any, with currency |
| `cost` | Existing reported cost, normalized as today |
| `settings` | Model, aspect, resolution and options sent, without credentials |
| `submitted_refs` | Ordered input digests and roles |
| `submitted`, `finished` | Timestamps for send and completion |
| `checked` | Reconciliation evidence, timestamp, terminal status and charge disposition |
| `error` | Existing sanitized reason. Never store upstream bodies, prompts or credentials. |

## Durable batch inputs

Before acknowledging a batch, persist its order and a private immutable request per item separately from receipts. Include target, prompt, ordered bindings, media digests, provider profile ID and settings revision. Pin required bytes until completion or cancellation. Resolve secrets only at dispatch. For browser projects sync the approved request and readiness fields into a revisioned server snapshot on enqueue. Later edits affect queued work only once synced. Show which revision is queued. A restart must not need an open tab.

## Scheduling rules

- Respect the server concurrency setting shared with analysis. Send in batch order. Start the next item when a slot frees.
- Before dispatch compare the pinned request with the current published project or latest synced browser snapshot. Verify target, prompt, approved master versions, bindings, available media and server settings revision. Otherwise mark it failed with the reason without sending.
- Atomically check and reserve each project and target on the server across one-tap, batch and Retry paths. Reject duplicates while any request is pending, active, unresolved or awaiting recovery. Only retry a sent request after reconciliation establishes it is terminal and cannot incur a charge. A completed take may be followed by a deliberately new take. A batch never contains the same target twice.
- Status polls may retry. Submissions never retry automatically.

## Acceptance checklist

- [x] Submit a synthetic batch of eight with concurrency two using a fake provider. Verify order, slot use, completion and takes registered in the right frames and references.
- [x] Pause, resume and cancel at each point. Verify that cancelled items made no request.
- [x] Kill the server during submission, after a task ID and during download. Verify `unknown` and `interrupted` states, provider checks and that no item is resubmitted without a recorded check.
- [x] Validate staged downloads before recovery, finish interrupted direct saves locally and preserve charge evidence for invalid images. Retry failed activity reads, retain open selections and mark submitted scenes before dispatch for offline merge checks.
- [x] Restart with the tab closed and pending work. Check unchanged payloads dispatch once and synced edits invalidate stale work. Resume a custom polling fixture by task ID with no new submission.
- [x] Attempt duplicate submissions through all three paths after an uncertain response, a confirmed charge and a still-active uncharged task. Verify zero additional submissions. Allow retry after a terminal uncharged failure.
- [x] Fail download, validation and storage separately. Recover twice from a fake provider or local result. Assert one submission, one receipt and one registered take.
- [x] Verify cost totals keep estimates and reported charges apart, and that receipts survive download, validation and storage failures.
- [x] Remove a master or frame after selection. Verify the item fails before sending.
- [x] Test at 320, 360, 390 and 412 CSS pixels and desktop.
- [x] Update the roadmap, README, START-HERE and TOOLS. Bump the service-worker cache. Run all repository checks with synthetic fixtures, verify CI and confirm the merged result on main before marking Phase 7 delivered.
