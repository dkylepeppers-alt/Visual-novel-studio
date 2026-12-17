# Visual Novel Studio integration plan

Run the complete production workflow on an Android phone, from importing a manuscript to reading the illustrated novel. Preserve the static browser app for offline use. Deliver each phase as a reviewable pull request with automated checks, synthetic fixtures and updated operating instructions.

## Architecture

One command in Termux with Debian PRoot starts FastAPI on loopback. It serves only web/ as static files. Keep vanilla JavaScript and split it into modules as features grow. The UI calls local endpoints for project storage, LLM tasks and image jobs. Reuse the existing Python renderers through provider adapters. No external hosting required.

Store API credentials on the backend, separate from projects and exports. Require deliberate user authorization for provider requests. Default to NanoGPT for text, SpicyAPI with configurable Seedream 5.5 for images, one concurrent job and automatic spending disabled.

## 1. Local backend and storage

- Provide startup, backend detection, local configuration, project creation, listing, reading and revision-checked writes. Support browser-only operation when the backend is absent.
- Keep private data outside the repository and served directory. Use SQLite for indexing, job state and application records. Define one owner for each field and a recovery path for interrupted writes.
- Preserve portable content in readable project directories. Target layout as production features arrive

```text
projects/<id>/
  AGENTS.md
  START-HERE-AI.md
  project.json
  manuscript/original.md
  characters/
  locations/
  objects/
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

Use a bottom bar for Library, Story, Assets, Scenes and Reader. Put queue, history, costs, project and API settings, diagnostics, import and export in a secondary menu. Provide light and dark themes, collapsible panels, compact cards, large previews, touch targets, swipe navigation, progress indicators and full-screen take comparison. Separate reading and production views.

Configure providers, keys, endpoints and models by task. Add connection checks and model discovery where supported. Include temperature, output limits, aspect ratio, resolution, concurrency, retries, budgets and reference defaults. Expose controls alongside their working backend operations.

## 3. LLM integration and import

Accept Markdown, plain text, pasted manuscripts, Studio projects and eventually production checkouts. Support NanoGPT and OpenAI-compatible text endpoints with configurable model IDs. Analyze chapters, beats, aliases, characters, physical details, wardrobe changes, locations, recurring objects, relationships, continuity and suggested anchors. Present editable counts and records. Allow merging, removing and regenerating entries before committing an analysis.

## 4. Skill integration and frame planning

Load relevant sections of the versioned, replaceable Visual Novel Illustrator skill. Preserve original text and exact anchors. Offer sparse, balanced, detailed and custom density based on narrative beats. Make scene placement editable.

Use @image1 as the facial master for a single character, head and bare shoulders for facial references and knees-up for character references by default. Derive expressions and gaze from the manuscript. Keep identity, wardrobe, physique, hair and environments consistent. Skip unnecessary single-use references. Write concise standalone prompts. Preserve existing masters, takes, held frames and placeholders. Continue independent work after a failed generation.

## 5. Reference workspace

Manage characters, locations and recurring objects. Track aliases, appearance, physique, wardrobes, alternate looks, lighting, camera angles, dependencies and linked scenes. Allow prompt generation and editing, uploads, generation, regeneration, comparison, master selection and locking, history and cost inspection. Use approved masters for dependent images.

## 6. Scene production

Show passage, anchor, cast, location, wardrobe, expressions, framing, ordered reference thumbnails, prompt, provider, model, settings, estimates and takes. Support AI rewrites with instructions, reordering references, external renders, alternate takes, master selection, moving anchors and splitting or merging frames. Preserve existing images on prompt changes. Connect SpicyAPI, NanoGPT and custom adapters.

## 7. Persistent queue and costs

Validate references, obtain quotes where supported, enforce budget and authorization, submit, monitor, download, register a new take and await review. Support selected jobs, missing references or frames, pausing, resuming, cancellation of pending work, retries, ordering, concurrency and restart recovery. Reconcile uncertain submissions before retrying to prevent duplicate charges.

Record provider, model, quote, reported cost, task ID, timestamps, settings, submitted reference identities, result and failure reason. Enforce project and session limits. Distinguish estimates from actual charges.

## 8. Reader and export

Hide missing illustration placeholders in reading mode. Preserve the illustrated manuscript order, inline anchors and alternate takes. Test portable round trips, including media and approval history.

## 9. Migration and external agents

Import existing IndexedDB libraries without losing images, prompts, history or takes. Support production directories, bundled instructions and skill updates for Codex, Claude Code and other assistants. Detect conflicting external edits and offer reconciliation. Keep all story content out of the framework repository.

## 10. Project assistant

Allow scoped requests such as revising prompts without masters, auditing chapter continuity, locating reference use, generating missing references and reducing frame density. Preview changes, respect locks, retain revision history and apply spending controls.

## Release order

Phases 1–7 form the core workflow. Prioritize reader/export and migration next, then the conversational assistant. Validate each increment on mobile widths and test provider behavior with mocks before any authorized live trial.
