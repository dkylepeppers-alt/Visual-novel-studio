# Phase 8 · Reader and export

**Status — planned.** One implementation PR after [Phase 7](PHASE-7.md). The [integration roadmap](INTEGRATION-PLAN.md#8-reader-and-export) tracks delivery. This document defines proposed behavior.

A reader should see the finished illustrated story with nothing from production in the way, and a writer should be able to move the whole project to another device or workspace and get back exactly what they had, including every take and every approval.

## The phone workflow

1. **Reader** shows continuous prose with selected masters at their exact anchors. Frames without a master leave no gap, label or placeholder. Draft controls stay hidden as today.
2. **Reader → Options** offers chapter navigation, font size and **Show alternate takes**. With that option on, an illustration with more than one take shows a small take switcher that changes only the view, never the master.
3. **More → Export project** keeps the vns/1 JSON. Before downloading, Studio runs **Check export** in the browser: it restores the file into memory and compares it with the saved project. The result lists any mismatch. Export is still allowed.
4. **More → Export reading copy** writes a single self-contained HTML file with the prose and selected masters, without prompts, notes, takes, receipts or production records.
5. **Library → Restore project** shows the same check after restore: manuscript checksum, frame order, anchors, takes, masters, references and decisions.

## Export contract

| Content | Rule |
| --- | --- |
| Manuscript | Byte-identical, including BOM, line endings and Unicode. Same structure checksum. |
| Frames | Same IDs, order including lettered inserts, `insert_after`, `source_lines`, plan, prompt history, inputs and review flags |
| Images | Every take, master and reference image once, by digest. Digests verified on restore. |
| History | All decisions and approvals with dates, and retired frames from the storyboard record |
| Production | Committed records, locks, reference plan and storyboard revisions |
| Receipts | Job IDs and reported costs on takes. Server receipts stay on the server and are excluded. |
| Excluded | Credentials, launch tokens, provider settings and server paths |

The reading copy uses the Reader's own placement code so positions match exactly. Embed images as data URLs. Include no scripts beyond optional chapter navigation.

## Round-trip check

- Compute a canonical digest per section: manuscript, frames, images, decisions, production and storyboard. Compare the in-memory restore against the saved project. Report the first differing item in each section.
- Run the same check for browser-only projects, disk projects with Phase 1B media files, and projects restored from a disk snapshot.
- A project that fails the check stays exportable. The report names what would be lost.

## Acceptance checklist

- [ ] Round-trip synthetic projects containing BOM, CRLF, lone CR, emoji, combining marks, lettered inserts, multiple placements at one anchor, alternate takes, locked masters, approvals and retired frames. Verify every section digest matches.
- [ ] Verify Reader hides frames without masters and shows the take switcher only when enabled, without changing the master.
- [ ] Verify the reading copy matches Reader positions and contains no prompts, notes, receipts, credentials or production data.
- [ ] Restore a disk project export into browser-only mode and back to disk. Verify media digests.
- [ ] Test at 320, 360, 390 and 412 CSS pixels, desktop and offline after reload.
- [ ] Update the roadmap, README, START-HERE and TOOLS. Bump the service-worker cache. Run all repository checks with synthetic fixtures, verify CI and confirm the merged result on main before marking Phase 8 delivered.
