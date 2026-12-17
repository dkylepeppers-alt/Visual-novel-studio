# Phase 7 · Persistent queue and costs

**Status — planned.** One implementation PR after [Phase 6](PHASE-6.md). The [integration roadmap](INTEGRATION-PLAN.md#7-persistent-queue-and-costs) tracks delivery. This document defines proposed behavior.

A writer should be able to select many frames or references, submit them together with one deliberate tap, leave the app, and come back to completed takes, clear failures and an honest record of what was charged. Studio must never pay twice for the same image because of a crash or a lost connection.

## The phone workflow

1. In **Scenes → Storyboard** or **Assets → Reference images**, choose **Select** and tick items, or use **Select missing**. A summary shows count, providers and models, the provider estimate where available, and items that cannot run with the reason.
2. **Submit batch** sends the ready items with one tap. Items that are not ready stay out of the batch. There is no spending check, quote gate or second confirmation.
3. **More → Queue** groups jobs by batch. Each job shows state, target, provider, model, reported cost, task ID and timestamps. Batches show progress and totals.
4. **Pause batch** stops sending new items. **Resume** continues in order. **Cancel pending** removes items not yet sent. Items already sent keep running and are reported.
5. A job in **Unknown** state was sent but its outcome is uncertain. **Check provider** queries status where the provider supports it. Otherwise **I checked: not charged** or **I checked: charged** records the user's finding. **Retry** is available only after one of those.
6. **Costs** shows reported charges and estimates separately, totaled by project, batch, task and model. A missing report reads "Cost not reported", never zero.

## Job states

| State | Meaning | Allowed actions |
| --- | --- | --- |
| `queued` | In a batch, not sent | Pause, cancel |
| `paused` | Batch paused before sending | Resume, cancel |
| `cancelled` | Removed before sending. No request was made. | None |
| `running` | Request sent or polling | None |
| `unknown` | Sent, outcome uncertain after a crash or connection loss | Check provider, mark checked |
| `complete` | Result saved | Open result |
| `failed` | Provider returned a definite failure | Retry |
| `interrupted` | Existing state for a stopped SpicyAPI poll with a task ID | Resume download |

Startup moves `running` jobs without a provider task ID to `unknown`, and those with a task ID to `interrupted` as today.

## Receipt contract

Extend the `jobs` table in `studio_jobs.py`. Add columns with migration. Never drop existing receipts.

| Field | Content |
| --- | --- |
| `batch`, `position` | Batch ID and order within it |
| `quote` | Provider estimate before submission, if any, with currency |
| `cost` | Existing reported cost, normalized as today |
| `settings` | Model, aspect, resolution and options sent, without credentials |
| `submitted_refs` | Ordered input digests and roles |
| `submitted`, `finished` | Timestamps for send and completion |
| `checked` | User's provider check: not charged or charged, with time |
| `error` | Existing sanitized reason. Never store upstream bodies, prompts or credentials. |

## Scheduling rules

- Respect the server concurrency setting shared with analysis. Send in batch order. Start the next item when a slot frees.
- Before each item, recheck it is still ready: target exists, masters and bindings are unchanged since selection, and settings revision matches. Otherwise mark it failed with the reason without sending.
- Keep the one-running-job-per-target rule. A batch never contains the same target twice.
- Status polls may retry. Submissions never retry automatically.

## Acceptance checklist

- [ ] Submit a synthetic batch of eight with concurrency two using a fake provider. Verify order, slot use, completion and takes registered in the right frames and references.
- [ ] Pause, resume and cancel at each point. Verify that cancelled items made no request.
- [ ] Kill the server during submission, after a task ID and during download. Verify `unknown` and `interrupted` states, provider checks and that no item is resubmitted without a recorded check.
- [ ] Verify cost totals keep estimates and reported charges apart, and that receipts survive download, validation and storage failures.
- [ ] Remove a master or frame after selection. Verify the item fails before sending.
- [ ] Test at 320, 360, 390 and 412 CSS pixels and desktop.
- [ ] Update the roadmap, README, START-HERE and TOOLS. Bump the service-worker cache. Run all repository checks with synthetic fixtures, verify CI and confirm the merged result on main before marking Phase 7 delivered.
