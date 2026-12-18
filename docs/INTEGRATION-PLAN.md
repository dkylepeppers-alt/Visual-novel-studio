# Visual Novel Studio integration plan

Run the complete production workflow on an Android phone, from importing a manuscript to reading the illustrated novel. Preserve the static browser app for offline use. Deliver each phase as a reviewable pull request with automated checks, synthetic fixtures and updated operating instructions.

## Delivery status

Update this roadmap and the affected guides in every implementation PR, including fixes and review follow-ups. See [AGENTS.md](../AGENTS.md#required-roadmap-and-documentation-updates) for the checklist. Status describes the code in this checkout. Use the linked PRs for merge state.

| Phase | Status | Delivered or next step |
| --- | --- | --- |
| 1 | Foundation delivered in [PR #4](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/4) | Optional local server, private snapshots, revision checks and restore |
| 2 | Workspace and provider configuration implemented in [PR #5](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/5) | Mobile navigation, appearance, previews, subscription checks, API profiles, model discovery, task defaults. |
| 3 | 3A merged in [PR #9](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/9), 3B in [PR #10](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/10) and 3C in [PR #13](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/13) | Import, outline, resumable analysis and the server-backed production workspace with selective revision and hand-off are on main. |
| 4 | Delivered in [PR #16](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/16) | [Storyboard planning](PHASE-4.md), illustration density, exact placements and continuity. Verified on main; Debian PRoot testing remains. |
| Pre-processor | Merged in [PR #17](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/17) | [Manuscript pre-processor skill](../.agents/skills/manuscript-preprocessor/SKILL.md) for scene headings and likely breaks before import |
| 1B | Delivered in [PR #19](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/19) | [Content-addressed media files](PHASE-1B.md), save reservations, collection, readable projections with external-edit detection and snapshot restore with media. Verified on main; Debian PRoot testing remains. |
| 5 | Merged in [PR #21](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/21). Implemented in [PHASE-5.md](PHASE-5.md) | Reference takes, approved dependencies, locks and the phone workspace. The README checks pass on main at `037cdb2`. Debian PRoot testing remains before Phase 5 is marked delivered. |
| 6 | Merged in [PR #22](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/22). Implemented in [PHASE-6.md](PHASE-6.md) | Scene editor panels, brief-driven prompts with provenance, rewrites, reference resolution with the previous frame, render settings and limits, structural edits and the custom image adapter. The README checks pass on main at `7c8e6aa`. Debian PRoot testing remains before Phase 6 is marked delivered. |
| 7 | Started, planned in [PHASE-7.md](PHASE-7.md) | Branch work adds recovery, image reconciliation and job cost totals. Durable batches and scheduling remain. |
| 8 | Started, planned in [PHASE-8.md](PHASE-8.md) | Reader hides draft controls and frames without masters. Alternate takes in Reader, round-trip export checks and a reading copy remain. |
| 9 | Planned in [PHASE-9.md](PHASE-9.md) | Library migration to disk, production directories and external edit reconciliation |
| 10 | Planned in [PHASE-10.md](PHASE-10.md) | Scoped project assistant with previewed change sets |

**PR #18 review clarifications on the planning branch.** Phase 1B reserves media during saves and preserves external edits for Phase 9. Phases 5 and 6 track approved take identities through reference changes and frame merges. Phase 7 separates recovery from resubmission and persists pending requests. Phase 8 verifies all portable fields against source digests. These remain implementation and regression requirements for the individual phase PRs.

## Architecture

One command in Termux with Debian PRoot starts FastAPI on loopback. It serves only web/ as static files. Keep vanilla JavaScript and split it into modules as features grow. The UI calls local endpoints for project storage, LLM tasks and image jobs. Reuse the existing Python renderers through provider adapters. No external hosting required.

Store API credentials on the backend, separate from projects and exports. Require deliberate user authorization for provider requests. Default to NanoGPT for text, SpicyAPI with configurable Seedream 5.5 for images, one concurrent job and automatic spending disabled.

## 1. Local backend and storage

**In this checkout** the optional FastAPI server uses a per-launch session. IndexedDB still owns live edits. Explicit disk saves write an initial manuscript and immutable, complete snapshots under `projects/<id>/revisions/<digest>/project.json`. SQLite indexes the current revision. The server rejects malformed frame text and take lists, syncs directory entries before publishing, and rejects stale updates. The snapshot limit is 128 MiB. See [disk setup and recovery](../README.md#local-server-with-disk-projects).

**Remaining work** includes the expanded directory layout below, separate media storage on disk and bulk library migration in later phases. [Phase 1B](PHASE-1B.md) specifies the layout and media files and lands before Phase 5. [Phase 9](PHASE-9.md) covers library migration.

**Phase 1B delivered in [PR #19](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/19).** `studio_disk.py` stores PNG, JPEG and WebP images once per project under `media/<sha256>` and publishes image-free revisions. Saves reserve their digests with a token, upload only missing files and publish under one project lock shared with upload and collection. Expired or aborted reservations must be renewed. Media is checked for type, size and digest on upload and rehashed whenever size or modification time changes. Older snapshots open unchanged. The next save extracts raster images, keeps SVG embedded byte for byte and refuses new SVG uploads. Open copy downloads missing images after the text. **More → Settings → Disk storage** reports revisions, media, size and projection conflicts, lists unused media and deletes it on a second tap. Every projection in the 1B layout is regenerated after each save and at startup, with per-file baselines in SQLite. Edits, deletions and additions made outside Studio are kept and reported, including a race during replacement. Jobs and analysis projections cover every browser copy saved to the project. **Restore project** accepts a digest snapshot with its media files and is strict for every .json: by the user's decision it imports nothing while a listed image is missing or damaged, even for a portable file. Images listed with a Drive ID count as accounted for by their link, so the metadata-only `studio.py pack` form still restores alone, exports and saves to disk without media files (user decision after review). The Phase 4 browser fixture now embeds its placeholder images. Regression coverage is in `tests/disk.py`. Review fixes from PR #19: malformed image records return 422 instead of 500; publication checks every record's size and type against its file, repeats included; Disk storage measures files under the project lock; projection refreshes commit write intents first, so a refresh interrupted midway resumes after restart without reporting Studio's own writes as conflicts; startup records browser copy keys from revisions saved before 1B, so their jobs and analysis project too; saving an unchanged snapshot keeps its revision number but still refreshes projections; Export project refuses while images from Open copy are still missing; and background image downloads keep reference name, prompt and framing while redrawing. Limits: a first save abandoned after uploading leaves a staging folder that collection cannot reach, because it has no revision; Debian PRoot was not tested. Verified on main: the README checks pass on main at `fc5225c`.

- Provide startup, backend detection, local configuration, project creation, listing, reading and revision-checked writes. Support browser-only operation when the backend is absent.
- Keep private data outside the repository and served directory. Use SQLite for indexing, job state and application records. Define one owner for each field and a recovery path for interrupted writes.
- Preserve portable content in readable project directories. Target layout as production features arrive

```text
projects/<id>/
  AGENTS.md
  START-HERE-AI.md
  project.json
  manuscript/original.md
  analysis/
  entities/characters/
  entities/locations/
  entities/wardrobes/
  entities/objects/
  relationships/
  continuity/
  narrative/
  production/reference-plan.json
  references/
  scenes/F001/
    scene.json
    prompt.md
    takes/
  renders/
  jobs/
  history/
  exports/
  .agents/skills/visual-novel-illustrator/
```

- Test restart recovery, isolation, stale edits, invalid inputs and compatibility with existing projects. Keep a user's current library intact during migration.

## 2. Mobile workspace and settings

**Merged in [PR #8](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/8)**, Studio adds a native model picker and **Load models** for each text and image task. Catalogs remain temporary and may omit models. Manual ID entry remains available.

**On the Claude model catalog branch**, Claude Code suggestions come from Claude Code's local model catalog cache instead of the fixed Sonnet, Opus and Haiku placeholders. The aliases remain the fallback when no cache exists. The cache reflects what Claude Code last fetched for the signed-in account and does not verify entitlements.

**On the task model catalogs branch**, **Load models** asks for the task's model type, so text tasks list only text models and image tasks only image models. NanoGPT image tasks use its `/image-models` catalog, which the text catalog omitted, and xAI uses its language and image generation catalogs. SpicyAPI becomes a text provider too: its chat models run through the OpenAI-compatible `/v1/chat/completions`, and its catalog is filtered by modality so video, audio, embedding and rerank models stay out. Other providers are filtered by declared output modality, and OpenAI by model ID. The review fix excludes embedding, audio, video, speech, transcription, rerank and moderation types, in any letter case, from both lists when no output modality is declared. Custom models with unknown or missing type information remain available in both. Catalogs are cached in the dialog per provider and type.

**In this checkout** projects have five primary destinations on a bottom bar up to 950 CSS pixels wide and a top bar on larger screens. Story shows the original text and a scene index. Assets holds reusable references. Scenes groups Storyboard and Editor. Reader shows the illustrated text. More groups Queue, History, Diagnostics, Settings and Export project. Import stays in Library. Color preferences persist on the device. The editor and History support horizontal swipes and Previous/Next. Images open in a full-screen viewer. History compares two takes. Progress counts selected masters.

**Provider settings** are available from Library and More → Settings with the local server. API profiles cover NanoGPT, SpicyAPI, OpenAI, Anthropic, xAI and separate custom text/image endpoints. Subscription profiles check local ChatGPT (Codex), Claude Code and Grok CLI sessions. Model suggestions come from provider catalogs, a local cache or CLI aliases as documented in [TOOLS.md](../TOOLS.md#provider-settings). Server defaults cover four tasks, text sampling, image framing and resolution, references, concurrency, status retries and reference defaults. Settings are encrypted on disk. Legacy plaintext settings migrate on startup.

**Review fixes** preserve the description in image controls, remove inactive controls inside previews and apply consecutive swipe gestures in queue order.

**Current generation behavior** uses the selected text and image profiles from Story, Assets and the scene editor. One tap submits the job. Cost reporting is informational only. No spending check, quote gate or budget approval is part of Studio. Credentials use a separate master key. See [storage and recovery](../TOOLS.md#protecting-settings). Connection checks do not run inference. Regression coverage includes CLI invocation, text and image request formats, and a browser flow with a synthetic local HTTPS provider.

**Review fixes from [PR #7](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/7), merged into main with [PR #6](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/6),** keep Story → Production notes editable and savable in browser-only mode or after a failed settings fetch; only the Analyze button needs provider settings. Provider costs in exponent form such as `2e-06` are normalized to decimal (`0.000002`), and negative, non-numeric or non-finite values are ignored. A reported cost and SpicyAPI task ID are saved as soon as the provider returns them, so Queue keeps them when a later status, download, validation or storage step fails. Reference generation now applies the same `@image` tag check as scene generation and rejects unresolved tags before any request. Draft prompt and Generate scene refuse expression, gaze or eyeline bindings from imported projects before sending anything. When another window has saved provider settings, the server answers 409 and the browser loads the new settings in place without redrawing, so drafts stay intact; the next tap uses them. A second review round bounds cost parsing (at most 30 digits and exponents from −30 to 12, so a short value like `1e1000000000` cannot expand in memory), records a cost returned by SpicyAPI task creation, keeps a cost from an earlier poll in the saved result when the final poll omits it, and keeps the loaded provider settings when a reload fails so the next tap can retry. Regression coverage adds cost notation and bounds, failure-path and multi-poll cost retention, tag rejection, stale settings with a failed reload, the role check and browser-only notes.

**Original goals**

Use a bottom bar for Library, Story, Assets, Scenes and Reader. Put queue, history, costs, project and API settings, diagnostics, import and export in a secondary menu. Provide light and dark themes, collapsible panels, compact cards, large previews, touch targets, swipe navigation, progress indicators and full-screen take comparison. Separate reading and production views.

Configure providers, keys, endpoints and models by task. Add connection checks and model discovery where supported. Include temperature, output limits, aspect ratio, resolution, concurrency, retries and reference defaults. Expose controls alongside their working backend operations.

## 3. LLM integration and import

On the PR #23 branch, Story filters manuscript receipts before the 100-job limit and opens scoped analysis progress. Structured runs retain reported token usage from truncated responses across retries. Both analysis paths allow local cancellation. Remote cancellation and live billing verification remain outside this patch.

See the [Phase 3 delivery plan](PHASE-3.md) for milestones 3A–3C and their acceptance tests.

Studio preserves UTF-8 sources and indexes passages locally. Manual narrative boundaries leave illustration frames unchanged. Blank restores discard derived passages. Draft prompt handles CR, LF and CRLF consistently with Reader. Restore discards boundary overrides if an external edit invalidated the working checksum. Revision matching is available in the parser. Editing an existing manuscript and selective reanalysis remain in 3C alongside mobile review and reference planning. **Story → Structured analysis** combines resumable provider analysis, validated extraction, alias resolution, relationships and continuity in one engine. It shares provider profiles and concurrency with generation, narrows repairs to identified passages and tracks reported tokens and costs. The 3B review fixes reject overlapping evidence matches, compare object owners by identity and flag ambiguous relationship targets. Provider changes refresh Story controls without resubmitting. A saved draft travels in the project. Long runs use a user-supplied context window and conservative byte estimates. Namesake labels and story-time ranks depend on provider evidence. Review, locks, incremental revision and reference planning remain in 3C. With 3C the local server implements every planned production route. Drafts are previewed against committed records and committed with a revision check. Phone review covers records, locks, approvals, merge and its undo, split, conflicts, scoped reanalysis, manuscript revision with stale citations and moved anchors, the reference plan and the vns-handoff/1 export. Review and edits need the local server; committed records reopen read-only offline. Review fixes cover alias reconciliation, continuity checks for partial runs, links from category-only runs, merge undo after revisions, UTF-16 citation checks, reversible conflict decisions, restore validation, project-bound sync, unsaved-edit prompts and placement anchors. Private file projections, Debian PRoot testing and verification on main remain.

**Manuscript pre-processor, delivered in [PR #17](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/17) and verified on main.** A bundled agent skill, `.agents/skills/manuscript-preprocessor`, prepares Markdown manuscripts organized by scene headings. Heading import previously merged every scene after a heading Studio could not parse, and paragraph import made one frame per paragraph. The script reports near-miss headings and offers repairs that preserve line numbers. On request it promotes bold titles, labels and breaks, or proposes likely scene breaks at sparse, balanced or detailed density from time and place cues, cast changes, break markers and length limits, with manual forced and refused breaks for the agent's review. It writes a manifest, an agent worksheet and a vns/1 project whose frames match heading import and whose outline marks scene headings as narrative scenes. The browser app is unchanged. Limits: heading detection and scene splitting are heuristic and English-oriented, promotion needs the user's choice of markers, and scene IDs are positional, so revisions are matched by heading line and title. Regression coverage uses synthetic text, checks Studio's heading pattern for drift and rebuilds the outline with web/manuscript.js. A manual browser restore of a generated project was verified; it is not part of CI. Review fixes keep longer code fences open, refuse outputs linked to the manuscript and replace outputs by rename, keep Studio's 48-unit titles writable when the cut splits an emoji, keep promoted chapter labels as chapters, treat a BOM-only line as blank like Studio, return status 2 for write errors and fold the skill description so YAML keeps it whole. Studio's own import still recognizes only the strict heading form.

**PR #17 review follow-up on the branch.** Heading cleanup and scene insertion now share fence detection. Neither changes fenced lines, even for forced splits. Studio still recognizes heading syntax inside code blocks, so the preprocessor reports those lines for review.

Accept Markdown, plain text, pasted manuscripts, Studio projects and eventually production checkouts. Support NanoGPT and OpenAI-compatible text endpoints with configurable model IDs. Analyze chapters, beats, aliases, characters, physical details, wardrobe changes, locations, recurring objects, relationships, continuity and suggested anchors. Present editable counts and records. Allow merging, removing and regenerating entries before committing an analysis.

## 4. Skill integration and frame planning

See the [Phase 4 delivery plan](PHASE-4.md) for the phone workflow, selection rules, frame contract and acceptance checks. Deliver the planner in one implementation PR after 3C.

**Implementation branch** — `claude/charming-shannon-xu6yi3` implements the plan in the browser (`web/storyboard.js`, `web/planner.js`) with no new server routes. `studio_skill.py` builds `web/illustrator-rules.json` from the bundled skill v2.3.2 and CI checks it for drift. Scenes → Storyboard → Plan illustrations offers whole manuscript, chapters and passage ranges at all four densities, previews additions, moves, preserved, replaced and retired frames with reasons, omissions and unillustrated passages, and writes accepted changes together against the previewed source and project revision. Frames gain a `plan` record with placement, coverage, brief, template and dependencies. The project gains a `storyboard` record with the draft, applied plan revisions, up to ten undo snapshots and retired frames. Suggest beats reuses structured analysis with the beat and anchor categories and Custom mode; its draft is committed in Story before a new preview. Limits on this branch: classification of beats is rule-based, planned dependencies list masters that Phase 5 must build, the previous frame is listed as a planned input rather than attached, new frames receive usable bindings as inputs with an empty prompt, and Debian PRoot was not tested. Review fixes on the branch keep frames restored after a plan and frames with edited references when undoing, refresh plan-attached inputs on later updates and restore them on undo, refuse combining across timelines, keep facial state in the frame's timeline, honor committed manual record edits, place manual frames right after their quote, count unmatched protected frames toward chapter allocations, save brief edits on protected frames, allow removing an applied pin, copy edits into the revision record and the saved draft, keep manual IDs unique, preserve the suggestion instruction and clear the preview whenever a planning control changes. CI passed on the first push of the pull request. Remaining: review and verification on main before Phase 4 is marked delivered.

Load relevant sections of the versioned, replaceable Visual Novel Illustrator skill. Preserve original text and exact anchors. Offer sparse, balanced, detailed and custom density based on narrative beats. Make scene placement editable.

Use @image1 as the facial master for a single character, head and bare shoulders for facial references and knees-up for character references by default. Derive expressions and gaze from the manuscript. Keep identity, wardrobe, physique, hair and environments consistent. Skip unnecessary single-use references. Write concise standalone prompts. Preserve existing masters, takes, held frames and placeholders. Continue independent work after a failed generation.

**Merged in [PR #16](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/16).** Verification on main and Debian PRoot testing remain before Phase 4 is marked delivered.

**PR #16 follow-up on the Phase 4 branch.** Applied manual frames retain brief and pin controls after the draft clears. Unpinning alone preserves placement and inputs. A later replan can still propose retirement. Offline cache 22 includes the planner fixes. Verified on main: the README checks pass on main at `fc5225c`.

## 5. Reference workspace

**Merged in [PR #21](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/21).** One implementation PR for [PHASE-5.md](PHASE-5.md). The goals below stay the original ones. The README checks pass on main at `037cdb2`. Debian PRoot testing remains before Phase 5 is marked delivered.

Manage characters, locations and recurring objects. Track aliases, appearance, physique, wardrobes, alternate looks, lighting, camera angles, dependencies and linked scenes. Allow prompt generation and editing, uploads, generation, regeneration, comparison, master selection and locking, history and cost inspection. Use approved masters for dependent images.

**What this branch ships.** Assets → Reference images follows the reference plan: priority, then character, wardrobe, location and object. An alternate look is a character fact whose field is `look`, `disguise`, `injury`, `scar` or `variant` and whose scope is `temporary` or `change`. Each row shows purpose, framing, mentions, linked records, the master, take count, lock and readiness. **Draft prompt** uses the text profile. **Generate reference** and **Upload take** add a take and leave the master unchanged. **Compare takes** reuses History. **Select master**, **Lock**, **Unlock** and **Record approval** are explicit. Nothing selects or approves by itself. Generate reference stays disabled until every dependency has a selected master and an approval of that asset ID, take version and digest. The server checks that claim again, and the image hash, before it writes a receipt or calls a provider. A replaced master keeps no approval. Frames store the master digest they were bound with and, when it differs, Scenes shows **Reference updated · review**. Frame prompts, inputs, takes and masters are not rewritten. A reference with no bindings can be archived and restored. Takes are not deleted. An older asset becomes one take that is its master. For a character, `record.reference.asset` stays the face. Build and look assets do not write that field. A wardrobe, location or object keeps that single legacy link. Service worker cache is 26.

**Review fixes on this branch.** Alternate-look ids are a SHA-256 of the full timeline and name. Merges retarget dependency ids, including on manual references. An archived reference keeps its takes but releases the plan row to the active replacement. An explicit Linked master is kept, including a cleared one; a build or look still cannot take the character's legacy link. Draft evidence uses saved field corrections and includes location and object facts. Draft prompt refuses an expression, gaze or eyeline dependency before any request. Unsaved reference fields survive a redraw. An older reference receipt, addressed by name, is saved as a new manual take and is not selected.

**What remains.** Phase 6 shows the difference between the stored digest and the new master. That shipped in PR #22, not in PR #21. The server checks the submitted approval claim and image bytes; it does not keep a second copy of the decision log. Reanalysis still preserves `reference.asset` through the existing 3C adopt path, and takes stay on the asset because analysis does not rewrite `project.assets`. Merge retargets a need ID onto the surviving record and keeps that asset's takes. Debian PRoot was not tested. This phase is delivered only after merge and verification on main.

## 6. Scene production

**Review fixes on the branch.** Structural undo preserves later work. Splits keep exact excerpt boundaries. Merges keep nested history, reserve aliases and warn about continuity that needs review. Previews expire on project, revision or sentence changes. Both sides of an anchor swap respect locks. The browser requires a server hold for frames with possible remote work. Confirmed terminal tasks no longer block merges. Drafts and notes stay with their project. Queue and Diagnostics display imported flags as text. Planning now carries timeline and input provenance, keeps manual bindings and leaves untouched briefs empty. Generation checks resets, shows the effective provider and records fixed OpenAI sizes. Custom resume checks the original endpoint. CLI continuity checks manifest order and searches embedded asset takes.

**Merged in [PR #22](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/22).** One implementation PR for [PHASE-6.md](PHASE-6.md). The goals below stay the original ones. The README checks pass on main at `7c8e6aa`, which also includes PR #23. CI passed on the PR #22 merge commit `18468e8` and on `7c8e6aa`. Debian PRoot testing remains before Phase 6 is marked delivered.

Show passage, anchor, cast, location, wardrobe, expressions, framing, ordered reference thumbnails, prompt, provider, model, settings, estimates and takes. Support AI rewrites with instructions, reordering references, external renders, alternate takes, master selection, moving anchors and splitting or merging frames. Preserve existing images on prompt changes. Connect SpicyAPI, NanoGPT and custom adapters.

**What this branch ships.** `web/scenes.js` holds the scene rules. Scenes → Editor shows a header with ID, chapter, narrative scene, line range, an excerpt of up to 600 characters, the insertion marker in context and review flags, then collapsible Brief, References, Prompt, Render and Takes panels. References, Prompt and Render start open; the choice is kept while Studio is open. **Brief** edits the visible instant, framing, camera, lighting, location, props and each visible person, and saves them with manual provenance; a replan keeps them. Missing expression and gaze are listed for the writer to fill in. **Resolve plan** attaches approved masters in dependency order and lists the rest with the reason and a link to Assets. A repeated image is attached once with both roles. **Attach previous frame** adds the last reliable selected take last, for blocking, lighting and object positions. It stays in the narrative scene and timeline, stops at a reset, and skips frames with no master, a master without approval, review flags, an anchor review, a prop insert or a take already attached. When nothing qualifies it offers the carried state in words. **Draft prompt** and **Rewrite** send the passage, title, notes, brief, bindings and continuity to the text profile and return a draft beside the prompt; only **Use draft** replaces it. Each saved prompt records provenance, version, job and instruction; earlier versions are kept, up to 50, and can be restored. **Render** saves provider, model, aspect, resolution and options per scene and flags provider limits for reference count, size, aspect, options and model before submission. **Get estimate** appears for SpicyAPI. **Generate scene** sends the saved prompt, the images in slot order and the source identity of each. A take records prompt version and text, inputs, settings, job or upload, reported cost and time. Changing the prompt, bindings or settings keeps every take and the master and flags `prompt-changed-since-master` until a new master is selected. A changed asset master shows both images and **Use new master**. Storyboard cards add **Move anchor**, **Split frame**, **Merge with next** and **Lock** or **Unlock**. Each is previewed and appears in undo. Split allocates the next lettered insert and keeps takes on the original ID. Merge keeps the first ID, gives incoming takes fresh versions with their origin, transfers no approval, keeps both histories, remaps selection, previous inputs and decisions and records an alias for the retired ID. It is blocked while either frame has queued, running, uncertain or unregistered work, and the server holds new jobs for both IDs while it saves. A result that arrives after a split is flagged on the frame that kept the ID. The server adds `POST /api/jobs/estimate`, `POST /api/jobs/hold`, `DELETE /api/jobs/hold/{token}`, a custom image adapter with task polling and resume, per-provider limits in settings and the request detail on each job. `studio_render.py` sends a previous-frame input after checking the earlier frame's selected version and digest. Service worker cache is 28. `tests/scenes.mjs` and `tests/scenes.py` cover the acceptance list with synthetic fixtures.

**Review fixes on this branch.** Two passes on the Copilot review of PR #22 were merged on this branch: the owner's commit (undo keeps later work, sourceStart/sourceEnd split boundaries, `planned`/`manual` input markers, a `terminal` job column, merge `affected` list, offline merge guard, lock and unlock in undo) and an assistant follow-up. The follow-up adds: escaped review flags in Diagnostics as well as Queue; the removed frame's revisions, brief, render, review and selection kept in merge history; merged-away IDs reserved in the planner; a planless frame gets no brief until one is edited; Move updates the saved scene and chapter; `sourceStart` and `sourceEnd` are checked as non-negative integers on import and by the server; scene render options refuse reserved keys and strings over 200 characters; a continuity row shows no move buttons.

**Changed assumptions and limits.** `prompt` stays a string. Its provenance is in `prompt_source` and earlier versions in `prompts[]`. A planless frame keeps a manual brief in `brief`. `review[]` stores the prompt, anchor and split flags; **Reference updated** is computed from digests. A merged frame covers both line ranges and sits at the end of the combined span. OpenAI offers 1:1, 3:2 and 2:3; another aspect is now refused rather than approximated. A scene request with references must send their source identities. Expression and gaze roles are refused when added, at submission and on the server. Only SpicyAPI returns an estimate. A draft waits in memory; after a reload it is retrieved from Queue. A merge hold expires after 120 seconds. A custom task is polled up to 120 times, then resumed from Queue.

**What remains.** Debian PRoot was not tested. Batch scheduling and reconciliation stay in Phase 7, alternate takes in Reader in Phase 8. This phase is delivered only after merge and verification on main.

## 7. Persistent queue and costs

**In progress on the [Phase 7](PHASE-7.md) branch.** One-tap image requests now keep dispatch and reconciliation records. Queue can recover private bytes or poll an existing task, blocks duplicate requests while billing is unresolved and sums reported costs by project and model. Polling after restart requires a user action. A charge without a saved result or a supported task ID retains its receipt only.

Still open are batch selection, immutable input snapshots, stale-input checks, scheduling with shared capacity, pause and cancellation, automatic poll resumption, batch and estimate totals, and full acceptance testing.

Validate references, submit on explicit user action, monitor, download, register a new take and await review. Support selected jobs, missing references or frames, pausing, resuming, cancellation of pending work, retries, ordering, concurrency and restart recovery. Reconcile uncertain submissions before retrying to prevent duplicate charges.

Record provider, model, quote, reported cost, task ID, timestamps, settings, submitted reference identities, result and failure reason. Distinguish estimates from actual charges.

## 8. Reader and export

**Planned in [PHASE-8.md](PHASE-8.md).** One implementation PR. The section below keeps the original goals.

Hide missing illustration placeholders in reading mode. Preserve the illustrated manuscript order, inline anchors and alternate takes. Test portable round trips, including media and approval history.

## 9. Migration and external agents

**Planned in [PHASE-9.md](PHASE-9.md).** One implementation PR. The section below keeps the original goals.

Import existing IndexedDB libraries without losing images, prompts, history or takes. Support production directories, bundled instructions and skill updates for Codex, Claude Code and other assistants. Detect conflicting external edits and offer reconciliation. Keep all story content out of the framework repository.

## 10. Project assistant

**Planned in [PHASE-10.md](PHASE-10.md).** One implementation PR. The section below keeps the original goals.

Allow scoped requests such as revising prompts without masters, auditing chapter continuity, locating reference use, generating missing references and reducing frame density. Preview changes, respect locks, retain revision history and preserve the one-tap generation workflow.

## Release order

Phases 1–7 form the core workflow. Prioritize reader/export and migration next, then the conversational assistant.

Remaining delivery sequence, one implementation PR per phase, each built to its phase document: [1B](PHASE-1B.md) → [5](PHASE-5.md) → [6](PHASE-6.md) → [7](PHASE-7.md) → [8](PHASE-8.md) → [9](PHASE-9.md) → [10](PHASE-10.md). A phase is marked delivered only after it is merged and verified on main. Validate each increment on mobile widths and test provider behavior with mocks before any authorized live trial.
