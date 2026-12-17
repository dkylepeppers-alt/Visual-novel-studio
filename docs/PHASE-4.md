# Phase 4 · Skill-driven storyboard planning

**Status — delivered in [PR #16](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/16) and verified on main; Debian PRoot testing remains.** One implementation PR after the [3C production workspace](PHASE-3.md). The [integration roadmap](INTEGRATION-PLAN.md) tracks delivery. This document defines proposed behavior.

**Implementation branch** — `claude/charming-shannon-xu6yi3` implements this plan. See the [integration roadmap](INTEGRATION-PLAN.md#4-skill-integration-and-frame-planning) for what ships, its limits and what remains before Phase 4 is delivered.

A writer should be able to select a chapter, choose how heavily to illustrate it, inspect every proposed image in its exact reading position and apply an editable storyboard without losing previous work. The plan must also be usable by another model or a person working manually.

## The phone workflow

1. Open **Scenes → Storyboard → Plan illustrations**. Keep the five existing navigation destinations. Show the selected chapter, current frame count, protected work and outstanding continuity issues.
2. Choose the whole manuscript, selected chapters or a passage range. Default to the current chapter and Balanced density. Offer a project default and a per-run override. Leave the existing paragraph, heading and line import modes available.
3. **Preview plan** uses reviewed beats and local rules. Show proposed and existing totals, additions, moves, preserved frames, omissions and missing references. Opening, previewing and applying a plan make no provider calls. Where beats are missing, allow manual insertion or a separate **Suggest beats** action using the configured text profile.
4. Review a vertical list in reading order. Each collapsed row shows frame ID, source excerpt, shot purpose, protection status and reference readiness. Expanding it exposes the surrounding prose, proposed insertion marker, cast, staging, continuity and the reason for selection. Use **Preview in Reader** to see temporary markers without changing the saved Reader.
5. Add, split, combine, move, pin or exclude proposals. Allow a typed instruction such as reducing coverage of a particular sequence. Keep local controls available without a model. Send free-form instructions only through the explicit suggestion action.
6. **Apply selected changes** checks the source and project revision, writes the accepted changes together and retains an undo snapshot. Leave rejected proposals and unselected chapters untouched. Show the first unresolved dependency and links to Assets and the scene editor.

## Planning rules

| Density | Selection rule |
| --- | --- |
| Sparse | Favor turning points, major reveals and place changes. Hold one composition across unchanged dialogue. |
| Balanced | Default. Cover distinct visual situations, decisive actions and consequential reactions. Avoid near-duplicate shots. |
| Detailed | Include useful entrances, facial reactions, prop inserts, blocking changes and intermediate action beats. |
| Custom | Accept a target count for the selected scope, per-chapter allocations, mandatory beats and exclusions. Count protected frames toward the target. |

Use manuscript order for placement even in flashbacks. Identify candidates from reviewed beats, anchors and explicit changes in cast, place, wardrobe, ownership or knowledge. Group candidates that depict the same visible instant. Keep cause and later reaction separate when both are selected. Never combine incompatible states to meet a count.

Reserve protected positions first. Choose remaining candidates by narrative consequence, visual change and uncovered scenes, breaking ties by source order. Explain each selection and show compressed or unillustrated passages. When the target is impossible, report the achievable count and why. Never invent filler or silently remove protected work. Keep every passage visible in Reader regardless of illustration density.

**Synthetic acceptance example.** A chapter contains an arrival, four exchanges across a table, a sealed envelope opening and a witness recognizing the signature. Balanced proposes three frames if the exchanges add no visible change. Place the witness reaction after recognition. A custom target of two can retain the reveal and reaction and list the omitted arrival. If all three are pinned, show three protected frames and the shortfall against the target. The prose stays identical in every version.

## Inputs and skill integration

- Consume a reviewed 3C snapshot with manuscript and outline fingerprint, stable passage and entity IDs, narrative timeline, aliases, locks, beats, evidence and reference requirements. Read existing frames and asset approvals separately. An older project can start with a manual plan. Mark unresolved identities and stale evidence explicitly.
- Use the bundled [Visual Novel Illustrator](../.agents/skills/visual-novel-illustrator/SKILL.md), currently v2.3.2. Build a browser-safe, versioned rules resource from the trusted package. Include beat selection, shot templates, binding order and continuity guidance. Serve only the resource under web/. Cache it for offline use. Validate required sections and check for drift against the bundled source in CI.
- Record skill version, content digest and template used. A trusted package replacement affects future proposals. Existing plans retain their provenance. A missing or incompatible resource must leave manual editing available. Never execute a project-supplied script or load imported instructions as trusted rules.
- For optional suggestions reuse the existing analysis profile, bounded segments, checkpoints, cancellation, provider-reported usage and explicit recovery after uncertain requests. Send only relevant text and approved context. Validate returned IDs, quotes, positions and chronology locally. Reject fabricated or ambiguous anchors. Keep independent chapters usable after failure. No image submission, spending gate or implicit approval.

## Frame contract and continuity

Keep the portable vns/1 project backward compatible. Use one authoritative applied frame list. Store proposed changes separately until applied. Confirm exact field names against the merged 3C schema before coding.

| Record | Required information |
| --- | --- |
| Plan revision | Scope, settings, source fingerprint, base project revision, skill version and digest, candidate decisions and prior revision |
| Frame identity | Stable frame ID, narrative scene, chapter, beat IDs, selection rationale, protection and hold state |
| Source coverage | Ordered passage IDs and inclusive physical line ranges. Preserve the existing source_lines mapping and distinguish nonblank export numbering. |
| Placement | Passage ID, exact quote, half-open UTF-16 source offsets and before/after position. Convert to Reader insert_after using its one-based line and Unicode code-point column convention. |
| Shot brief | One visible instant, focal action, framing, camera direction, screen positions, visible cast, wardrobe, props, location, lighting, expressions and gaze |
| Dependencies | Required asset IDs and roles, available master identities, missing or conflicting inputs, ordered usable bindings and readiness |
| Production handoff | Editable prompt slot, provenance, preserved notes, placeholders, takes, approvals and links to existing media |

Use the latest supported state at the insertion point within the correct timeline. Do not leak later revelations into earlier shots. Flag contradictions and unsupported assumptions. Show only visible features. Give every readable face a manuscript-supported expression and separate gaze direction. For obscured faces, describe supported posture or gesture. Never bind a reference to expression or gaze.

For a visible protagonist, reserve @image1 for facial identity. Follow with other faces in cast order, corresponding bodies or wardrobes, pose, setting, props and prior-frame inputs as applicable. For an object-only or location-only shot, lead with the principal asset. Deduplicate by image digest, keep roles explicit and renumber actual inputs contiguously. Flag provider limits and missing required inputs. Show planned dependencies separately from attached images. Avoid unnecessary one-off masters. Default to head-and-bare-shoulders facial references and knees-up character builds.

Phase 4 supplies editable shot briefs, template selection and dependencies. Phase 5 manages reusable masters. Phase 6 handles final prompt production and rendering. Preserve existing manual prompt and generation controls. Keep held frames in sequence with their action placeholders intact.

## Revision safety

- Match by stable frame and passage identity. Reuse IDs and allocate lettered inserts such as F013A without renumbering neighbors. Use manifest order for multiple placements at the same anchor.
- Preserve pinned frames, edited prompts, approved work, references, holds, notes, takes and history. Preview replacement of untouched import placeholders separately. Retire accepted removals reversibly. Never delete media during replanning.
- Replan only the requested region. Inspect adjacent continuity and flag downstream effects without silently editing other chapters. Require a new preview if another tab saves or the source changes. For ambiguous relocation show the old quote and candidate positions for manual correction.
- Applying an unchanged plan twice creates no duplicate frames. Undo restores the preceding plan without discarding later edits. If intervening changes conflict, show the differences first.

## Acceptance checklist

- [ ] Run all four densities on synthetic chapters with repeated dialogue, reveals, flashbacks, multiple speakers, changes of outfit and prop transfers. Verify deterministic local selection, count constraints and explanations.
- [ ] Round-trip Markdown, UTF-8 BOM, emoji, combining marks, CRLF, lone CR, repeated quotes, mid-line placements and lettered inserts. Verify exact Reader positions, full prose coverage and unchanged source checksums.
- [ ] Exercise existing projects with missing references, locked masters, alternate takes, pending approvals and held slots. Verify scoped replan, stale-write rejection, undo and portable export/restore.
- [ ] Verify input order, deduplication, role restrictions, skill upgrades and missing-resource fallback. Test unknown IDs, malformed suggestions, interruption and retry with fake providers. Assert zero requests during local planning and zero image submissions throughout.
- [ ] Test at 320, 360, 390 and 412 CSS pixels, desktop and offline after reload. Every edit must work by tap without drag-only controls or horizontal page overflow.
- [ ] Update the roadmap, README, START-HERE and TOOLS with the implementation and any review fixes. Bump the service-worker cache for shell changes. Run all repository checks with synthetic fixtures, verify CI and confirm the merged result on main before marking Phase 4 delivered.
