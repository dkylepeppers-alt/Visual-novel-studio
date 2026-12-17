# Phase 3 · From manuscript to production records

A writer should be able to import an entire novel on a phone, check who appears where and when, correct the analysis, and carry a portable reference plan into frame planning. The manuscript stays authoritative. Model output is a draft. Manual editing and reading must continue offline.

## Delivery contract

Phase 3 has three deliverables. Keep related tasks and their acceptance checks together in one PR per deliverable. Use internal checklists for individual features. Update this plan, the integration roadmap and affected operating guides with each change, including review fixes. Run the README checks with synthetic data, verify CI, address reviews and confirm the result on main before marking a milestone delivered. Test narrow Android layouts and Debian PRoot compatibility. Keep private projects, credentials and receipts outside the checkout. Use fake providers in tests. A deliberate request starts analysis. Show usage and reported costs without a spending check, quote gate or second approval. Never submit a job just because a project was opened.

## Milestones and acceptance

### 3A · Local ingestion and stable structure

Merged in [PR #9](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/9) — multi-file import, source checksums, local indexing, manual boundaries and a revision matching helper are implemented. See [storage details](../TOOLS.md#local-manuscript-structure). Existing-project revision editing remains in 3C. Review coverage includes blank restores, BOM-prefixed headings and prompt extraction across CR, CRLF and LF files.

- Accept UTF-8 Markdown, text, paste, existing Studio projects and multiple ordered chapter files. Defer DOCX, EPUB and PDF. Retain exact sources, filenames, formatting, SHA-256 digests, ordered boundaries and revision history. Keep the original through edits.
- Parse headings, chapter titles and numbers, scene breaks and paragraphs locally. Show counts, token estimates and a navigable outline. Support manual boundary corrections independently of illustration placement.
- Extend vns/1 additively. Keep free-text analysis, frame anchors, assets, takes and approvals intact. Offer migration for older projects. Validate or rebuild derived indexes on restore.
- Pass when CRLF, Unicode, repeated paragraphs, blank sections, reordered files, insertions and corrected boundaries round-trip. Unchanged passages keep their IDs when offsets shift. No provider required.

### 3B · Analysis engine

One run takes a complete manuscript through extraction and continuity checks to an evidence-backed draft.

**Merged in [PR #10](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/10)** — Story now runs one serial analysis using the selected profile. Results are browsable by record, evidence and passage. The [operating guide](../TOOLS.md#structured-analysis) records the actual API and limits. Settings retain the configured sampling and output limits instead of overriding the profile with the planning defaults below. Local matching uses exact names and explicit aliases. The model must distinguish namesakes and supply chronology. The run tracks provider-reported token totals and costs. Review checks cover overlapping quotes, owner aliases, ambiguous relationship targets and provider changes between tabs. Explicit save keeps a portable draft. Record editing and reference planning follow in 3C. Verify on main before marking delivered.

#### Resumable analysis

- Reuse text profiles and durable jobs. Offer Quick, Standard (default), Detailed and Custom settings with categories, instructions and project overrides. Provide progress, pause, resume, cancellation and retry from the phone.
- Pack by chapter, scene, paragraph, sentence then token. Start with an 8,000-token target, 16,000 ceiling, 400 overlap, 8,192 output reserve, temperature 0.2 where supported, concurrency one and two safe retries. Fit actual provider limits including instructions and schema. Use a tokenizer or conservative estimate. Split further on confirmed context rejection. Give each passage one owner across overlaps.
- Prefer schema output, then JSON mode, then prompted JSON with validated extraction. Validate types, references and source spans. Preserve valid records and repair only invalid items within retry limits. Checkpoint successful segments by revision, configuration and model. Surface ambiguous submissions for reconciliation without silently resending.
- Pass when a long synthetic manuscript survives restart, malformed JSON, throttling, context failure and cancellation without losing completed work or duplicating records.

#### Evidence-backed extraction

- Extract characters, aliases, age, species, physical traits, appearance variants, wardrobe components and changes, nested locations and layout, recurring objects, ownership and presence. Allow additional attributes.
- Tag every fact with provenance (explicit, inferred, proposed, user-defined, unknown or conflicting), passage, chapter, quote and range where applicable, confidence, model and revision. Verify exact quotes against the source. Keep guesses separate from confirmed facts. Offer Strict, Assisted (default), Automatic and Manual gap handling.
- Pass when every claimed quotation can be opened at the exact source and invented evidence is rejected. Missing traits can remain unknown.

#### Identity and continuity

- Consolidate aliases, distinguish namesakes, link relationships and track events in narrative and story-time order. Represent dreams, flashbacks, uncertain time and jumps. Separate enduring traits from temporary conditions. Carry state forward until change or uncertainty. Flag contradictory evidence for review.
- Pass when aliases, similar names, flashbacks, partial outfit changes and object transfers reconstruct the expected state at a selected passage without rewriting the source.

### 3C · Production workspace

Review the draft, maintain it through revisions and hand approved records to Phase 4.

**Implementation branch, not yet merged** — Story now has Manuscript, Overview, Chapters, Timeline, Issues and Analysis. Assets has Characters, Locations, Wardrobes, Objects and Reference images. A saved draft is previewed against committed records and applied with a revision check into the vns/1 `production` field. Records support editing, record and field locks, approval, rejection, removal, restore, bulk actions, merge, split, undo of the last 20 commits, conflict resolution and citations that open the highlighted source. **Edit manuscript** saves a revision. Unchanged citations move with their passages, changed ones become stale, and line anchors shift or are flagged. Chapters runs selected chapters or changed passages for a category group. A record can be regenerated from its citations. Reference needs are ranked and the Phase 4 hand-off exports reviewed records without renders. See the [storage details](../TOOLS.md#production-records) and [phone workflow](../START-HERE.md#review-production-records). Coverage: `tests/production.mjs`, `tests/review.py` on 320–412 px with an offline reopen, scope and focus checks in `tests/analysis.py`, and selected and targeted runs against the local HTTPS fixture. Verify on main and on an Android phone before marking delivered.

Changed assumptions and limits:

- Review stays in the browser so it works offline. The proposed `entities/*`, `analysis/compare`, `analysis/{id}/commit` and `continuity/state` routes are not built. Comparison, commit and continuity state run in `web/production.js` and travel in project JSON and disk revisions.
- Preview with a revision check applies to analysis drafts. Single record edits, status changes, merges and splits commit directly and rely on Undo. Merge asks for confirmation.
- Record matching uses kind and exact name or alias. Namesakes need a split or distinct model labels. A selected run uses the previous selected segment as prior context, not the neighbouring passage.
- Undo covers record and issue changes. A manuscript revision is a commit that cannot be undone from Overview. Frame anchors are remapped by common leading and trailing lines, not a full diff.
- Reference priorities use simple counts of cited passages and chapters. Linked masters are chosen by hand. The hand-off names the skill path rather than embedding a skill version.
- The GitHub Pages workflow now copies every module in web/, including the new `production.js` and `review.js`. It previously omitted the Phase 2–3 modules.
- Remaining: Android device and Debian PRoot verification, desktop pass of the end-to-end flow, and a side-by-side revision comparison view beyond the fact preview.

#### Mobile review

- Within Story expose Manuscript, Overview, Chapters, Timeline, Issues and Analysis. In Assets expose Characters, Locations, Wardrobes, Objects and Reference images. Link counts to filtered records and citations to the text.
- Allow editing, field and record locks, approval, rejection, bulk actions, merge, split, removal, restore and targeted regeneration. Preview changes before committing a draft with a revision check.
- Pass when a phone user can resolve a conflict, undo a mistaken merge, save and reopen offline, with no lost edits or overlapping navigation.

#### Selective revision

- Compare revisions by passage. Support full, changed or selected chapters, entity, wardrobe, continuity and category runs. Invalidate dependent summaries and downstream state. Show added, changed, stale and removed facts before applying.
- Pass when editing one chapter reuses unaffected work, flags downstream conflicts, preserves manual edits, locks, masters, takes and approvals, and rejects a stale concurrent commit.

#### Reference plan and handoff

- Rank reference needs as essential, high, normal, low or excluded. Skip unnecessary one-offs. Record dependencies and link existing masters. For one character use @image1 for facial identity, head and bare shoulders for the facial master and knees-up for build. Take gaze and expression from the manuscript.
- Export reviewed entities, continuity, beats, anchors and reference requirements. Phase 4 loads the versioned illustrator skill and chooses frame density and placements. Existing image generation remains separate.
- Pass an end-to-end synthetic import, interruption, review, revision, export, restore and handoff on phone and desktop. Verify no missing links, duplicated IDs or implicit renders.

## Data and execution design

Use project-scoped immutable identifiers such as CH001, SC001, P000001, CHAR001, APP001, OUTFIT001, LOC001, OBJ001, REL001, BEAT001, EVT001, CONFLICT001 and ANC001. Narrative scenes are distinct from frame IDs. Store revision-specific line ranges and half-open offsets independently of IDs. Never recycle retired IDs. Ambiguous matches require review.

Run five logical passes for structure and chronology, provisional extraction, identity consolidation, visual continuity and production consolidation. Combine compatible requests when useful. Flow from import and configuration through local parsing, segment analysis, alias resolution, timeline validation, review and explicit commit.

IndexedDB owns live browser edits. Portable project JSON carries committed data. Disk snapshots remain immutable. SQLite indexes jobs and revisions. Proposed private projections below are derived from the same revision, never competing editable copies.

- manuscript/ with original.md, revisions/, passages.json and structure.json
- analysis/ with manifest.json, configuration.json, overview.json, checkpoints/, revisions/ and conflicts.json
- entities/ with characters/, locations/, wardrobes/ and objects/
- relationships/relationships.json and continuity/ with events.json, timeline.json and states.json
- narrative/ with chapters.json, scenes.json, beats.json and anchors.json
- production/reference-plan.json and project.json

Proposed local API under /api, reusing existing authentication, project scoping and jobs where possible. On the 3C branch only the analysis routes exist, with `scope` and `focus` options. Entity, compare, commit and continuity routes are replaced by browser-side logic so review works offline.

| Method | Route |
| --- | --- |
| POST | analysis/start, analysis/{id}/{pause,resume,cancel,retry,commit}, analysis/compare |
| GET | analysis/{id}, analysis/{id}/results, analysis/{id}/conflicts |
| POST | entities/{type}, entities/merge, entities/split |
| PATCH | entities/{type}/{id} |
| GET | entities/{type}/{id}/evidence, continuity/state |

Keep project text out of logs. Treat imports and provider responses as untrusted data. Test each adapter with synthetic responses and preserve manual workflows when the local server is unavailable.
