# Phase 10 · Project assistant

**Status — planned.** One implementation PR after [Phase 9](PHASE-9.md). The [integration roadmap](INTEGRATION-PLAN.md#10-project-assistant) tracks delivery. This document defines proposed behavior.

A writer should be able to ask for a project-wide change in plain words, see exactly what would change, and accept all, part or none of it. The assistant edits drafts. It never approves, renders or overrides a lock on its own.

## The phone workflow

1. Open **More → Assistant**. Choose a scope: whole project, chapters, frames or references. Type a request or pick a starter.
2. **Ask** sends one request with the text profile. Usage and reported cost appear when it finishes.
3. The answer is either a report, such as a continuity audit or where a reference is used, or a **proposed change set**. The change set uses the Storyboard preview: each item shows before and after, reason, and whether a lock or approval blocks it.
4. Select items and **Apply selected**. Studio writes them together with the revision check and keeps an undo snapshot. Blocked items cannot be selected until the writer unlocks the target.
5. Requests that need images, such as generating missing references, produce a selection in the Phase 7 queue. The writer still taps **Submit batch**.

## Supported requests

| Request | Result |
| --- | --- |
| Revise prompts for frames without masters | Proposed prompt edits with provenance |
| Audit continuity for a chapter | Report of contradictions with evidence links, and optional proposed brief fixes |
| Where is this reference used | Report of frames, bindings and master digests |
| Generate missing references | Queue selection of Phase 5 references that are ready, and a list of those blocked by dependencies |
| Reduce frame density | A Phase 4 plan preview at a lower density for the scope, using the local planner |
| Free-form | Proposed edits limited to prompts, briefs, notes and reference prompts. Anything else is reported, not proposed. |

## Rules

- Send only the scoped text, briefs, prompts and approved context. Never send images unless a request needs a reference image and the writer confirms it per request.
- Validate every proposed ID, field and position locally. Reject fabricated targets, edits to locked or approved fields, and changes outside the scope.
- Reuse the analysis engine's bounded segments, checkpoints, cancellation, usage reporting and explicit recovery after uncertain requests.
- Applied changes record the request, job ID and prior values in revision history. Undo restores the prior values without discarding later edits, or shows the conflict.
- The one-tap generation workflow stays unchanged. The assistant never selects a master, records an approval or submits a job.

## Acceptance checklist

- [ ] Run each supported request against synthetic projects with fake providers. Verify reports, proposals, scope limits and usage display.
- [ ] Return malformed, out-of-scope and lock-violating proposals and verify they are rejected or blocked with reasons.
- [ ] Apply, partially apply and undo change sets. Verify revision history, stale-write rejection and that takes, masters and approvals are untouched.
- [ ] Verify that no image is sent, no job is submitted and nothing is approved by the assistant.
- [ ] Test interruption and retry, at 320, 360, 390 and 412 CSS pixels, and desktop.
- [ ] Update the roadmap, README, START-HERE and TOOLS. Bump the service-worker cache. Run all repository checks with synthetic fixtures, verify CI and confirm the merged result on main before marking Phase 10 delivered.
