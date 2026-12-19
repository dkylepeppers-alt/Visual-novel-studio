# Private project bridge

## Project assistant storage and inference

The local server persists conversations by disk project in SQLite. The panel retrieves the latest 50 turns first. Load older conversations expands the window in groups of 50 up to 500 turns. Up to four prior successful exchanges with matching scope, revision and settings supply context. Deleting a conversation leaves saved project revisions and undo records intact. Keep the database private.

The server rebuilds enabled Illustrator guidance from the bundled skill and checks its digest against the browser selection. Project files cannot supply rules. The catalog also offers hashed manuscript heading and beat guidance. History requires matching guidance, frame and reference selections. Visual turns never enter follow-up context. Vision detection uses a conservative model-name check. Choose up to eight local raster images per turn (32 MB encoded total). Studio checks the owner, version and digest and sends each image with every analysis call in its segment, including the continuation after a frame inspection. CLI profiles accept text only.

Frame evidence respects split offsets in UTF-16 units and handles LF, CRLF and CR. Invalid offsets block transmission. The server checks the analysis settings revision before each model call and rejects Agent replies that edit unselected fields. Stop retains usage reported by an in-flight call. A running turn occupies one shared generation slot with image jobs and structured analysis. When every slot is busy, Send fails before any provider call. Stop releases the slot at once, although an in-flight call can still finish. Local production checks read the project job list without submitting or retrying jobs.

Studio sends bounded segments in manifest order, with up to 12 frames and 25 references per segment. A short excerpt of the preceding findings provides continuity. Studio records each completed segment and validates all proposals before saving any change. A merge may name the adjacent selected frame in the next segment. Reference facts follow the Assets rules: stale facts are omitted, a saved record correction replaces the latest ongoing value and temporary or changed facts keep their own values. Failed or stopped analysis requires a new request. The server retains used run IDs after conversation deletion to prevent replays.

The Node worker uses Pi to request selected frame details. Studio handles analysis credentials, provider calls, validation and revision writes. Usage reflects provider reports. Missing costs are unknown. Check your provider before retrying interrupted requests.

Assistant image jobs use the Phase 7 request builders and scheduler. The server resolves media from the saved revision and records the run, batch and job IDs in the queue admission transaction. The conversation shows job states on reconnect. Stop cancels unclaimed work. If the server exits between a successful save and batch admission, the conversation reports the missing submission at restart. A lost response never triggers automatic resubmission. Use Queue to reconcile an uncertain charge or retrieve a completed result. Undo preserves receipts and takes. The inverse patch restores every field of the frames it covers, including prompt, notes and brief edits made in the same turn. Job registration checks accept a take held by a frame before the change retired it.

Storyboard suggestions reuse the planner and sentence placement tools in Node. The model supplies frame IDs and sentence starts. Studio computes actual changes locally, checks pending work during the save transaction and stores a private inverse patch. Undo checks frame order, affected values and storyboard history. Resolve an overlap or request a new comparison if these have changed.

## Local manuscript structure

The optional vns/1 field `structure` uses version 1. The working manuscript remains in `manuscript`. File sources retain names, decoded UTF-8 including BOM, SHA-256 and offsets in their original concatenation with two LF separators. The draft uses normalized LF only when edited. Exports and disk snapshots include originals and prior drafts, increasing storage use. Treat backups as private even after deleting text in the import editor.

Restore ignores imported passage IDs and rebuilds derived passages, chapters and narrative scenes from source history. Empty and whitespace-only manuscripts have no outline. Reader, frame planning and Draft prompt treat CR, CRLF and LF as line breaks while preserving original file contents. Source lines are one-based inclusive. Slice offsets are zero-based UTF-16 with an exclusive end in the corresponding revision. Passage IDs match exact text after newline normalization, with equal-count repeats matched in occurrence order. Changed repeat counts allocate fresh IDs and mark those passages for review. Chapter and narrative scene IDs follow the starting passage. Heading lines, common numbered chapter labels and standalone Markdown dividers are heuristics. A manual override is keyed by passage ID. Replacing the working manuscript externally without updating its checksum clears old overrides on restore to avoid assigning them to unrelated passages. The estimate uses four UTF-16 units per token. It does not enforce a provider limit.

### Pre-processing scene headings

`.agents/skills/manuscript-preprocessor/scripts/preprocess.py` checks a UTF-8 Markdown manuscript before import. It uses only the standard library and never contacts a provider. It mirrors two Studio rules: the **Markdown heading** split in web/studio.js, which needs `#` marks followed by a space or tab with at most three leading spaces, and the outline heuristics in web/manuscript.js. The report compares today's heading and paragraph counts. `--fixed` writes a copy that repairs near-miss headings in place, so line numbers, newlines and a BOM are kept. `--promote bold,labels,breaks` also turns bold title lines, plain chapter or scene labels and `***` breaks into headings. `--split sparse|balanced|detailed` proposes scene headings inside sections from time and place cues at a paragraph start, changes of recurring names, break markers and length limits, avoiding a split between two dialogue paragraphs. Each heading replaces the blank line above the scene. Repairs and split proposals preserve fenced code, including trailing heading marks and blank lines. Studio still recognizes valid headings inside fences during import. `--split-at` and `--keep-together` take paragraph start lines to force or refuse a break. `--manifest` writes `vns-scenes/1` JSON, `--worksheet` a per-scene template and `--project` a vns/1 project for **Restore project**. The project carries the repaired text as its source and outline overrides keyed by passage ID, which mark scene-level headings as narrative scenes. Outputs must be outside the Studio checkout and never replace the input or an existing file without `--force`. Exit status is 0 when clean, 1 for findings at the `--fail-on` level and 2 for unreadable input or refused output.

Run Python commands from the Studio checkout after installing requirements.txt. Use a separate, trusted private directory for all project files. Only the web directory belongs on a static server.

## Provider settings

The local server shows connections and task profiles on the **Settings** page, reached from Library or Settings. Connections are grouped by brand: Claude (Claude Code CLI or Anthropic API), ChatGPT (Codex CLI or OpenAI API), Grok (Grok CLI or xAI API), NanoGPT, SpicyAPI and Custom endpoint. A card reads *subscription CLI installed* when the CLI is on the server PATH. Only **Test sign-in** confirms the account. Browser-only hosting keeps manual editing, project export and the existing project render preference. Server preferences are separate from exported projects.

**Load models** checks the saved connection for the selected task and lists only models of that task's type: text models for the Assistant and prompt rewrites, image models for references and scenes. NanoGPT and xAI publish separate catalogs (`/image-models`; `/language-models` and `/image-generation-models`), and SpicyAPI filters `/models` by `modality`. Text lists include only chat models, never embedding, rerank or classifier models. Video and audio models appear in neither list. Other catalogs are filtered by their declared output modality or type. OpenAI's listing has no type, so IDs such as `gpt-image-*` and `dall-e-*` count as image models, and embedding, speech, transcription, moderation and video models are left out of text. Declared output modalities take precedence over model type. Otherwise, embedding, audio, video, speech, transcription, rerank and moderation types appear in neither picker, in any letter case. Custom models with missing or unrecognized types remain visible in both. Save credential or endpoint changes first. Lists last until Settings is reopened. The selected ID persists after **Save settings**. Enter an ID manually if the catalog is incomplete.

### Subscription accounts

This follows the [Marinara connection pattern](https://github.com/Pasta-Devs/Marinara-Engine/blob/main/docs/connections/subscription-clis.md) of using installed tools under the server user's account. Install the CLI in the environment that runs Studio. On Android, a CLI installed only in Termux may be unavailable inside Debian PRoot. Run the sign-in command there before checking the connection. Studio never asks for subscription tokens.

| Text profile | Terminal sign-in | What Test connection checks |
| --- | --- | --- |
| ChatGPT | `codex login` | `codex login status` must identify ChatGPT. Suggestions use the local Codex model cache when available. |
| Claude | `claude auth login` | `claude auth status` must report a Claude account. Suggestions use the model IDs in Claude Code's local catalog cache (`~/.claude/cache/model-catalog`, or `$CLAUDE_CONFIG_DIR`) when available, otherwise the Sonnet, Opus and Haiku aliases. Neither verifies entitlements. |
| Grok | `grok login` | `grok models` must return model IDs. This checks the catalog only. |

No account test sends a chat message. Analysis and prompt drafting invoke the selected signed-in CLI with a temporary working directory. Use a trusted installation and user configuration. CLI model IDs are optional. Grok output may include a startup banner before its JSON reply. The CLI controls its sampling and output limits. CLI availability and account access depend on the installed versions and platform. Models may also be entered manually. Sessions are distinct from the separately billed API profiles.

### Assistant profile

Settings store `defaults.assistant`, a text profile used by the Assistant, structured analysis, Analyze manuscript and Suggest beats. Prompt drafting and rewrites use it too while `defaults.prompts_same` is true, the default for new servers. A settings file saved before Phase 11A has no `assistant`: on load, Studio copies `analysis` into it and sets `prompts_same` to false, so existing servers keep both models. The legacy `analysis` field is kept for compatibility and is no longer read. `GET /api/settings` reports each subscription CLI as `cli` when its command is on the server PATH, otherwise `missing`, and returns `vision`, the model-ID pattern the server uses to allow image inspection. The browser uses the same pattern for its capability line. The server checks again before sending.

When selecting a text API or replacing a configured model, enter a nonblank model ID. Subscription CLIs can use the account default. Studio allows unrelated settings edits while a text profile is still unconfigured. The Assistant caches successful catalog lookups by provider and settings revision. Reselect the provider after a failed lookup to retry. Saving a model clears image selections and updates the destination and image controls in place.

### API profiles

| Connection | Server environment override | Catalog base URL |
| --- | --- | --- |
| NanoGPT | `NANOGPT_API_KEY` | `https://api.nano-gpt.com/api/v1` |
| SpicyAPI | `SPICYAPI_API_KEY` | `https://api.spicyapi.ai/api/v1` |
| OpenAI | `OPENAI_API_KEY` | `https://api.openai.com/v1` |
| Anthropic | `ANTHROPIC_API_KEY` | `https://api.anthropic.com/v1` |
| xAI | `XAI_API_KEY` | `https://api.x.ai/v1` |
| Custom text or image | Separate saved keys | Trusted HTTPS base URL ending before `/models` |

Save a profile before testing. A test issues a GET to the base URL plus `/models`, or the provider's typed catalog path, with no project content. Redirects are refused. Custom connections can test public catalogs without keys. Built-ins require keys. Public catalogs may respond even with invalid credentials. Test connection lists text models for providers that offer text and image models for image-only providers. Suggestions cover the returned listing, which may be partial. Choose a task provider, then type in its model field for suggestions. Tests do not validate generation access.

### Protecting settings

Saved keys are write-only from the browser. Leave a field blank to retain it or check **Remove stored key on save**. Changing a custom URL drops the old key. Environment keys take precedence. The server encrypts the complete settings document with Fernet and a randomly generated owner-only key. On startup it converts the previous plaintext file atomically and drops old spending fields. Old copies and backups may still contain plaintext.

The launch token is not a provider credential. With `--token-file` or `VNS_TOKEN_FILE` it is kept in a separate private file, for example `~/.config/visual-novel-studio/session-token`, never in settings, projects or exports. Keep the key at `~/.config/visual-novel-studio/master.key` or specify a private path with `VNS_KEY_FILE` before startup. Back it up separately. A missing or mismatched key stops settings decryption. Restore the matching pair to recover. Encryption protects a copied settings file. Access to both files or the running server account can still expose credentials. Project data, job results and receipts are separate and unencrypted.

### Structured analysis

GET `/api/jobs?project=…&task=analysis` filters by project and task before returning the latest 100 receipts. Omit `task` for the mixed queue. Structured analysis counts provider-reported tokens even when the response reaches the output limit.

POST `/api/jobs/{id}/cancel` cancels a running manuscript analysis locally. Structured runs use `/api/analysis/{id}/cancel`. Late responses cannot publish results. Provider billing may continue.

**Story → Structured analysis** uses the Assistant profile, its sampling settings and output limit. The default model window is an estimate of 32,768 tokens. Set the actual window for the selected model. Studio conservatively budgets a token per serialized UTF-8 byte, targets 8,000 units per segment (512–16,000), reserves space for the prompt, schema and response and includes up to 400 bytes of prior context. It starts a segment at each chapter and prefers scene and passage breaks, then sentences and character boundaries. The maximum run is 2 million source characters, 100,000 passages and 10,000 initial segments. No tokenizer or provider lookup runs at import.

Auto requests a JSON schema on OpenAI and xAI and falls back to JSON mode and prompted JSON on explicit unsupported-format errors. Other profiles use prompted JSON by default. Schema and JSON settings let compatible endpoints opt in. Anthropic and CLIs use prompted JSON. All paths validate records locally. Rejected context sizes can split a segment. HTTP 429 has two delayed retries. A malformed answer or invalid evidence permits two repair requests per attempt. Each can incur usage. Valid facts survive retries. Timeouts and unknown outcomes stop the run. When all invalid passage IDs can be located in a short list, repairs resend just those passages with prior context. Reported costs and token totals include only usage returned by the provider.

Authenticated local routes use POST /api/analysis/start (POST /api/analysis remains an alias), GET /api/analysis?project=… for latest status, POST /api/analysis/{id}/{pause,resume,cancel,retry}, GET /api/analysis/{id} for run status, GET /api/analysis/{id}/results for the completed draft and GET /api/analysis/{id}/conflicts for its conflicts. One run occupies one shared generation slot. The private SQLite database retains source segments, settings revision, profile, options, progress, facts, reported cost and results, including cancelled work. Keep it outside web/. Restart marks active runs interrupted. A settings revision change blocks resumption. The server does not retrieve the manuscript from a remote library.

The optional vns/1 productionDraft field contains the source and outline fingerprint, profile, options, typed records, conflicts and timeline. Fact citations use UTF-16 offsets verified within one owning segment. Repeated quotes need more context, including overlapping matches. An exact quote establishes location, not truth. Entity IDs are local to the draft. Distinct namesakes depend on the model supplying distinct labels. Explicit aliases resolve by name. Object ownership comparisons use the resolved name and retain the original evidence. Ambiguous owners are excluded from continuing state and ambiguous relationship targets remain unlinked. Both appear as issues. Ambiguity and unexplained persistent changes are flagged. Proposed and inferred facts do not establish ongoing state. The timeline retains narrative order and chronology indexes provider-supplied ranks within each thread. No attempt is made to infer missing dates from unrelated chapters.

### Production records

The local server owns committed records (`studio_production.py`). Its private SQLite keeps one workspace per browser project with records, issues, committed runs, changed passages and the last 50 history entries. Every change sends the project and the revision it was based on. A stale revision returns HTTP 409 and the browser reloads the records. Record IDs such as CHAR001, LOC001, OUTFIT001, OBJ001, REL001, EVT001, BEAT001, ANC001 and CONFLICT001 are never reused.

| Method | Route |
| --- | --- |
| POST | analysis/compare (a run, or a before and after manuscript), analysis/{id}/commit?revision=… |
| POST | entities/{type}, entities/merge, entities/split (also undoes a merge) |
| PATCH | entities/{type}/{id} (fields, locks, status, reference priority and asset, conflict resolution, stale citation removal) |
| GET | entities/{type}/{id}/evidence, continuity/state?project=…&end=…&timeline=… (state before a UTF-16 offset) |
| GET, PUT | entities?project=… to read the workspace or seed it once from a restored copy |

A comparison is stored until it is committed or another change lands. Committing a draft keeps locked records, locked fields, manual values and approvals. Explicit alias citations join a character's names unless the alias field is locked or another character already uses the name. A scoped run replaces evidence only inside its passages and categories. Its persistent values are then checked against all retained evidence, and unexplained changes become issues. Wardrobes and relationships from a category-only run link to the committed character with that name or alias; an ambiguous name becomes an issue. Accepting a conflict as a change requires the field to be unlocked. Reopening, keeping or dismissing it restores the cited fact. Restored workspaces must include every record field, including `locked` and `reference`. A manuscript revision moves citations in unchanged passages after an exact quote check on UTF-16 offsets and marks the others stale. Merge undo data moves with them. Stale citations stop affecting continuity. The browser keeps the committed copy in vns/1 `production`, moves illustration line anchors outside the edited block and flags anchors inside it. Source lines and the placement line (`insert_after`) are remapped separately.

### Storyboard planning

**Storyboard → Plan illustrations** runs in the browser (`web/storyboard.js`). Opening, previewing and applying a plan make no provider, server or network requests. It reads the committed records in vns/1 `production`, the outline in `structure`, the frame list in `frames` and the bundled rules resource `web/illustrator-rules.json`. A project without production records can still be planned by hand.

Candidates come from active beat and anchor records and from explicit changes: location, wardrobe and object-owner facts with scope `change`, character facts whose field names an entrance, arrival, exit or departure, and event facts about knowledge. A beat's type comes from its field when the field names a type (arrival, action, reveal, reaction, turning, place, outfit, transfer, insert, blocking or dialogue), else from keywords in the field and value. Candidates in the same sentence of one passage and the same timeline are one visible instant unless one is a reaction. Combine refuses a reaction with its cause and proposals from different timelines. Manual frames are never grouped and go right after their exact quote. Committed manual edits in a record win over its extracted facts, as in the production workspace. Wardrobe, ownership, lighting, expression and gaze come only from the frame's own timeline. Sparse selects turning points, reveals and place changes, one per type in a narrative scene. Balanced adds decisive actions, reactions, arrivals, wardrobe changes, transfers and knowledge changes, one per type in a passage. Detailed adds entrances, inserts, blocking and intermediate actions. Dialogue is never selected. Custom ranks by type weight, visible change and uncovered scenes, breaking ties by source order, and stops at the target and any chapter allocation. Protected and pinned frames are reserved first and count toward the target and their chapter's allocation.

A frame is protected when it is pinned, held (`status: "held"`), has a master, takes, approvals, a prompt, notes, edited references (including removing every planned input) or prompt history. Protected frames are never moved or retired by planning. An edited shot brief on a protected frame is saved on its own, leaving placement, prompt and media alone. **Unpin** on an applied frame records an unpin decision in the draft (`edits.unpins`) and Apply clears `pinned`. Untouched import placeholders are listed separately. Accepted removals move the frame to `storyboard.retired` with its media references. Nothing is deleted.

Applied frames keep `source_lines` and gain optional fields. `pinned` is a boolean. `plan` holds `candidate`, `beats`, `scene`, `chapter`, `type`, `rationale`, `coverage` (`passages`, physical `lines` and the skill's `nonblank` numbering), `placement` (`passage`, exact `quote`, half-open UTF-16 `start` and `end`, `position` before or after), `brief`, `template`, `dependencies`, `revision` and `skill` (name, version and digest). `insert_after` is derived from the placement as a one-based line and a Unicode code-point column. New frames start with an empty prompt and the usable bindings as `inputs`. Missing masters and the previous frame stay listed as planned dependencies, not attached images. When a later plan updates or moves a frame whose inputs still match its previous plan, the inputs follow the new bindings. Edited inputs stay. Inputs follow the bundled order: faces with a visible protagonist (the character with the most citations) in @image1, then wardrobes, location and props. Object-only shots lead with the principal object. Inputs that share an image digest are merged with both roles. More than 10 inputs is flagged. Build masters have no link in 3C records and are not bound.

New frames take lettered IDs after the preceding frame (F013A, F013B) or the next number after the last frame. IDs of live and retired frames are never reused. The optional vns/1 field `storyboard` (version 1) stores the project default `settings`, the in-progress `draft` (scope, settings, edits and instruction), applied `revisions` (each with its own copy of the edits) with scope, settings, source fingerprint, base project revision, skill provenance and every decision, `current`, `retired` and up to 10 `undo` snapshots. Apply checks the stored project revision and manuscript checksum, so a save in another tab requires a new preview. Undo restores placements, pins, inputs the plan refreshed and frame membership. Later prompt, note, reference, pin and take edits stay. A frame added by the plan and edited later, including a reference or pin, is retired instead of removed. Frames restored or added after the plan stay at their reading position. Manual frame candidates take IDs (MAN001, MAN002) unique across drafts, applied frames and retired frames. Changing the scope, chapters, range, density, target or allocations clears the preview, so Apply always matches the visible settings.

`python studio_skill.py` rebuilds `web/illustrator-rules.json` from `.agents/skills/visual-novel-illustrator/SKILL.md`. It holds text only: beat selection, binding order, expressions, manifest and lean-prompt sections and five templates, with the skill version, source checksum and a content digest. `python studio_skill.py --check` fails when the file has drifted from the skill. The browser loads only the copy served from web/ and caches it offline. A missing or incompatible file turns automatic selection off and leaves manual planning available. Projects never supply rules.

**Suggest beats** starts a Structured analysis run limited to the passages in the planner scope and the beat and anchor categories, in Custom mode with the planner instruction quoted as data. It uses the analysis routes, profile, checkpoints, repairs and recovery described above. Its draft goes through Preview changes and Commit like any other run before planning uses it.

### Running jobs

The server reads the selected task profile on each request. API text profiles use Chat Completions, except Anthropic Messages. SpicyAPI chat uses `/v1/chat/completions`. Some OpenAI reasoning models use their own temperature. Native CLI profiles use signed-in headless sessions. **Analyze manuscript** is a single request, so the entire manuscript must fit the selected model’s context window. Drafting a frame prompt sends only that frame's passage, title, notes, brief, reference labels and continuity.

Image profiles support SpicyAPI tasks, OpenAI generation and multipart edits, xAI generation and edits, and NanoGPT or compatible JSON generation with `input_references`. Choose model IDs, sizes and aspect ratios the provider accepts. OpenAI offers 1:1, 3:2 and 2:3 as 1024×1024, 1536×1024 and 1024×1536; another aspect is refused before any request rather than approximated. xAI uses a single image object for one bound reference and an ordered array for multiple references. SpicyAPI accepts up to 10 MB per reference here. Use local PNG, JPEG or WebP images. Drive links and demo SVGs need local raster replacements. Studio validates slot order, prompt tags and image hashes before upload, for reference and scene jobs alike. A reference prompt with an `@image` tag but no bound image is rejected without a request. Expression, gaze and eyeline bindings are refused before Draft prompt, Generate reference or Generate scene sends anything. The server limits request bodies to 128 MiB and individual results to 25 MB.

**Generate reference** posts to `POST /api/jobs` with task `references` and `target` set to the reference's asset ID. `framing` is `free`, `face` or `figure`. When the reference depends on other masters, `references` carries those images in slot order and `basis` carries one `{asset, version, selected, digest}` claim per image. The server rejects the request with HTTP 409 before it writes a receipt if a claim is missing, the approval is not for the selected version, or the digest does not match the image it accompanies. A hash mismatch is HTTP 422. No provider request is made. A facial master with no dependencies sends no `references` and no `basis`. The same job ID cannot be reserved twice. When the job completes, Studio adds one take to that reference and does not change its master. The take stores the version, image digest, job ID, reported cost, the submitted input digests and the time. An upload stores `upload: true` instead of a job ID. **Draft prompt** uses task `prompts` and the same target, and only the text profile.

**Jobs** sets concurrency and extra SpicyAPI status-check attempts. There is no spending gate. The server records IDs, provider, model, task profile, reference digests, state and any reported cost in SQLite. A reported cost and a SpicyAPI task ID are stored as soon as the provider returns them, so a failed download or validation keeps them. A cost from task creation or an earlier status poll stays on the receipt if the final poll omits it. Costs are stored in plain decimal notation; exponent values such as `2e-06` become `0.000002`. Values with more than 30 digits or an exponent outside −30 to 12 are treated as not reported. A request made with an outdated settings revision gets HTTP 409 and the browser reloads the settings. Output files live in the private home under `results/`. Queue shows the latest 100 receipts for the current browser project, older active and unresolved jobs and the other members of those batches. A restored copy has its own ID. Save retrieved results to the project before moving devices. Run one server per data directory.

**Generate scene** posts task `scenes` with `target` set to the frame ID. `text` is the saved prompt and `prompt_version` its version. `references` carries the images in slot order and `inputs` one `{slot, role, source, id, version, digest}` per image: `source` is `asset` with the asset ID and its selected version, or `previous` with the earlier frame's ID and selected take. The server refuses a request with HTTP 409 when the counts or a digest disagree, and with HTTP 422 for an out-of-order slot, an expression, gaze or eyeline role, the same image twice, unresolved `@image` tags or a provider limit, all before a receipt. `render` optionally overrides the scene profile: `provider`, `model`, `aspect`, `resolution` and `options`. Choosing another provider clears the model, so set one. Options are up to 12 lowercase keys with plain values. Keys that Studio sets itself, such as `prompt`, `model`, `image_urls`, `input_references`, `aspect_ratio`, `resolution` and `size`, are refused. The job keeps a `detail` record with the mode, instruction, prompt version, inputs and the effective settings, so the take can record what was sent. **Draft prompt** and **Rewrite** for a frame use task `prompts`. `mode` is `draft` or `rewrite`, and a rewrite needs a non-empty `instruction`. The text is a JSON source with the title, passage, notes, brief, references, continuity and, for a rewrite, the current prompt and instruction. A rewrite uses its own system instruction that returns only the revised prompt.

Provider limits are checked in the browser and again on the server. Nothing is truncated.

| Image provider | References | Per reference | Aspect ratios | Extra options |
| --- | --- | --- | --- | --- |
| SpicyAPI | 10 | 10 MB | Any Studio aspect | Yes, merged into the task input |
| NanoGPT | 10 | 25 MB | Any Studio aspect | No |
| OpenAI | 10 | 25 MB | 1:1, 3:2, 2:3 | No |
| xAI | 10 | 25 MB | Any Studio aspect | No |
| Custom image | 10 | 25 MB | Any Studio aspect | Yes, sent as `options` |

The Jobs reference limit applies when lower. Studio aspects are 1:1, 2:3, 3:2, 3:4, 4:3, 9:16, 16:9, 4:5, 5:4 and 21:9.

**Get estimate** posts the same scene request to `POST /api/jobs/estimate`. For SpicyAPI it uploads the references and calls `jobs/quote`, returning `estimate` and `maximum` without creating a task, a receipt or a job. Other providers return `estimate: null`. **Merge with next** posts `{project, targets}` to `POST /api/jobs/hold`. The answer has a `token` and the existing jobs for both frames. Until `DELETE /api/jobs/hold/{token}`, or 120 seconds, a new job for either frame gets HTTP 409.

### Custom image adapter

The Custom image profile uses its saved HTTPS base URL and key, sent as `Authorization: Bearer`. Studio posts JSON to `{base}/images/generations`:

```json
{"model": "your-model", "prompt": "@image1 ...", "n": 1, "aspect_ratio": "16:9", "resolution": "2k",
 "input_references": ["data:image/png;base64,..."], "options": {"seed": 7}}
```

`input_references` lists the images in slot order and is omitted with none. `options` is omitted when empty. Return either an image as `{"data": [{"b64_json": "..."}]}` or `{"data": [{"url": "https://..."}]}`, or a task as `{"task_id": "..."}`. Task IDs use letters, digits, `.`, `_`, `:` and `-`. Studio then polls `GET {base}/images/tasks/{task_id}` every five seconds. Answer `{"task_id": "...", "status": "queued" | "running" | "succeeded" | "failed", "data": [...]}`. Studio stops at `succeeded` with `data`, or at `failed`, `expired` or `canceled`. A `cost` field in either answer is recorded as the reported cost. A task ID is saved as soon as it arrives. After 120 polls, or when polling fails, Queue offers **Check provider** or **Recover result** for the original task. An HTTP error after dispatch without a task ID leaves the outcome unknown. Image URLs must be public HTTPS hosts.

OpenAI image receipts record `size` as 1024x1024, 1536x1024 or 1024x1536 for 1:1, 3:2 or 2:3 respectively. The CLI requires continuity to precede the target in manifest order. It can read shared image bytes from asset masters and alternate takes.

Custom image receipts store a SHA-256 fingerprint of the submission endpoint. Resume requires a matching URL. Older receipts without a fingerprint cannot resume automatically. A provider-confirmed failure sets `terminal` and stops polling. Billing can still be unresolved. The server locks the same project, image task type and target against duplicate generation while running, interrupted, unknown or recoverable. Scene merges respect unresolved receipts.

SQLite migration adds `submitted`, `finished` and `checked`. Older failed image receipts lack a dispatch marker and require conservative reconciliation. Studio records dispatch immediately before transport and stages downloaded bytes privately under `results/<id>.pending` before validation. Successful publication normally removes that file. Restart checks a saved result first. Use `POST /api/jobs/{id}/resume` for local recovery or a supported status poll. A direct response lost before staging with no task ID cannot be retrieved.

`POST /api/jobs/{id}/check/charged` records a charge without inventing an amount. Only `POST /api/jobs/{id}/check/ended-uncharged` releases an uncertain receipt for a deliberate new request. Both actions record the user finding and timestamp. A charge or saved output prevents clearing the receipt this way. `GET /api/jobs/costs?project=…` sums reported job costs by provider and model across all receipts for that browser project. Estimates, structured analysis runs and CLI records are excluded. Missing reports stay separate from reported zero.

### Persistent image batches

On restart, Studio validates staged images and finishes interrupted local saves even without a provider task ID. Invalid bytes alone do not count as a recoverable result. Studio still checks charge evidence and remote task IDs before allowing reconciliation.

`POST /api/batches` accepts a browser `revision`, a list of image job payloads in `items` and an optional linked `disk` with ID and revision. The entire JSON request shares the 128 MiB limit. An immediate SQLite transaction reserves all targets and writes ordered receipts with batch ID, position and snapshot number. Private `pending_images` rows store the immutable prompts, ordered bindings and encoded bytes separately from receipts. Jobs load provider credentials at dispatch. Only the local server processes this queue. Run one server per private home.

`GET /api/batches/activity?project=…` returns targets, state and sync revision. The browser posts updated descriptors without image bytes, or null for an unavailable target, to `POST /api/batches/sync`. The server compares ordered digests, bindings, prompt, versions and render options. Older syncs cannot overwrite newer ones. A mismatch invalidates waiting work. Linked disk jobs conservatively fail if the published revision changes, even on unrelated edits. Offline changes have no effect until synced. The worker checks settings revision and validates pinned media before dispatch. It shares the configured concurrency limit with structured analysis and single jobs.

`POST /api/batches/{id}/pause`, `/resume` and `/cancel` affect unsent jobs. Cancel releases the private request. In-flight jobs continue. Queue collects completed results on this browser project by job ID and leaves masters unchanged. Reopening a result cannot add a second take for the same job. **Review retry** uses the current saved inputs and the same reservation checks as a new batch.

SpicyAPI estimates are matched for one hour by project, target, settings revision and request content. Estimates and reported costs are separate USD decimal amounts on receipts and in project, batch and model totals. Unquoted jobs contribute no estimate. A cancellation can retain its estimate. No quote is required.

On restart the server automatically checks original SpicyAPI or custom task IDs interrupted by shutdown. It never creates a replacement task to recover a result. A custom endpoint must match the saved fingerprint. Other uncertain requests require checking the provider account before starting another job. Uncertain submissions are never retried automatically. Scene estimates remain separate from charges. No spending gate is added.

## Open a production project

Use a verified local checkout of a version 2 production project. A Git bundle can be cloned into a new directory. A ZIP must be extracted first. Keep the original untouched. The packer reads JSON-compatible project.yaml, 01_Manuscript/original.txt, 05_Production/scene-manifest.json and 05_Production/asset-map.csv. It checks the manuscript hash and preserves input slots, take records and manuscript order.

```sh
python studio.py pack ../private/novel ../private/read.studio.json
```

Import the result through **Library → Import JSON**. This metadata-only form uses Drive links for remote images. A manifest array alone also works for scene review without a manuscript. To display thumbnails offline, embed media from a trusted directory of originals named by SHA-256 using `--cache DIRECTORY`, or fetch it directly with `--drive`. Add `--history` to include alternate media. These options can produce very large files.

For a connected snapshot, set GOOGLE_ACCESS_TOKEN privately with read access to Drive and Sheets. Use an OAuth access token from your own Google integration. Supply the native Sheet ID and tab explicitly. The live overlay reads A3:D through the planned row count and matches A to the frame ID, C to prompt and D to notes. Missing or duplicate IDs stop import.

```sh
python studio.py pack ../private/novel ../private/current.studio.json \
  --drive --sheet "$SHEET_ID" "$TAB"
```

This captures the selected checkout plus live text. It does not scan for new masters or publish drafts to the source. Compare live versions before applying any changes. For managed production reconciliation use the [refresh procedure](.agents/skills/visual-novel-illustrator/repository/REFRESH.md) and its trusted live.py. Review changes and preserve snapshots.

## Disk project directory

The local server keeps one directory per disk project under `projects/<id>/` in the private home. `revisions/<digest>/project.json` is authoritative and SQLite names the current one. `media/<sha256>` holds each PNG, JPEG or WebP image once. The server checks type, size and digest on upload, and again whenever a file's size or modification time changes.

A save reserves every image it needs with `POST /api/projects/{id}/media/missing`, which returns a token, its expiry and the digests to upload. `PUT /api/projects/{id}/media/{sha256}?token=` stores each missing image and renews the reservation. The save itself passes the token. It is rejected if the token expired, a referenced image is absent or damaged, or the revision is stale. A failed save releases its reservation. Reservations last 15 minutes. `GET /api/projects/{id}/storage` reports revisions, media, size, unused media and projection conflicts. `POST /api/projects/{id}/media/collect?revision=` deletes only media outside every revision and live reservation. `DELETE /api/projects/{id}?revision=` deletes the whole disk project when the revision is current and no job for it is queued, running, paused, unknown, interrupted or recoverable and no Assistant request on it is running (HTTP 409 otherwise). In one SQLite transaction it removes the project row and the project's media, projection, key, Assistant and skill records, and records a tombstone in `deleted_projects`. The folder is then moved to `deleting/` under the Studio home and removed. Startup finishes a removal a crash interrupted. Job history is kept. The tombstone stays, so a reservation for that id returns HTTP 410 and a staging save with it returns 409. Reservation, upload, collection and publication share one lock per project.

After each save and at startup Studio regenerates readable projections of the current revision: `project.json`, `manuscript/` (prior drafts, passages, structure), `analysis/` (manifest, configuration, overview, checkpoints, completed drafts, conflicts), `entities/`, `relationships/`, `continuity/` (events, timeline, states), `narrative/` (chapters, scenes, beats, anchors), `production/reference-plan.json`, `references/<asset>.json`, `scenes/<frame>/` (`scene.json`, `prompt.md`, `takes/`), `history/<frame>.jsonl` and `jobs/<job>.json`. Analysis and jobs come from the server's own records for the browser copies saved to this project, including failed jobs without a take. Projections never contain image bytes, credentials, launch tokens or provider settings. External edits require explicit review. Studio records the digest it wrote for each file. A file that was edited, deleted or added outside Studio is left as found and listed under Disk storage until reconciled or restored. If a file changes while Studio replaces it, the outside copy is kept, or moved to `.studio-conflicts/` when both writes collide. Studio records what it is about to write before a refresh, so a refresh interrupted midway resumes on the next start. Saving an unchanged revision still refreshes the projections. **Export project** refuses while a disk copy's images are still downloading, so a portable file always carries every image it lists.

## External changes

Opening a linked project reuses media and snapshot checksums when file identity, size and timestamps match. **Check for changes** and CLI status rehash protected files. Studio opens regular files without following links and reports a directory replacing a file as unsafe. Apply claims the reviewed file before publication and rejects stale bytes, unreviewed brief fields and inconsistent prompt history or flags.

After installation, **Production directory** only shows the path and installed version. Explicit updates refresh unchanged instruction templates using recorded installation hashes. Preserve custom instructions separately before updating if Studio reports a conflict.

Use the local server environment and the directory printed by **Production directory**. For example:

```sh
python studio.py status "$PROJECT"
python studio.py skill-update "$PROJECT"
```

Status lists paths and reasons. The updater installs the repository templates and bundled skill and records version transitions in SQLite. Existing plan provenance is unchanged. Keep custom instructions separate from bundled files. See [START-HERE-AI.md](templates/START-HERE-AI.md) for allowed paths and fields. Incoming images are archived in .studio-inbox after review. Studio stores accepted bytes by digest and generates a new take record.

On open or **Check for changes**, the server compares files against their baselines. Review uses the published revision. Each Apply checks the revision and reviewed file digest or absence under the publication lock. Unresolved files remain on disk. Studio keeps the last written scene and reference JSON in SQLite, so accepting a prompt leaves a pending brief reviewable. The server rejects unrelated changes to the submitted project. Save local edits first. Review again if another editor changes the file. Links and special files must be removed before review. Status and skill updates require the server dependencies. No provider calls are needed.

## Reader and verification

Studio accepts decimal byte counts from asset-map.csv for embedded images in CLI packs. It checks the decoded size and any supplied SHA-256, then stores the byte count as a number.

The Reader and the standalone HTML use `web/reader.js` and the storyboard coordinate conversion. Line and code-point anchors map to offsets in the original UTF-16 string. Newlines are normalized only for display. Matching anchors preserve manifest order. Chapter navigation uses the rebuilt passage index. Font size stays in browser preferences. Switching takes does not write to the project.

**Settings → Export reading copy** embeds locally verified master bytes as data URLs in a script-free HTML file. The file contains no production fields. Frame titles and alternative images stay out of the markup. Original image files can still contain their own metadata. A linked master without local bytes prevents creating a self-contained copy.

Portable vns/1 exports and new disk snapshots carry `verification` with `version: 1`, `algorithm: SHA-256` and a `sections` map. Studio hashes the saved source before writing the file. Each hash covers compact UTF-8 JSON with recursively sorted object keys, original array order and exact strings. The manuscript section hashes the JSON string. The independent structure checksum hashes the raw manuscript text. The map includes ordered frame and asset IDs, individual records, queue, structure, production, storyboard draft and undo history, and remaining project metadata. Device keys, browser revisions, credentials, server configuration and the map itself are excluded. Server receipts stay private. Job IDs and costs on takes remain portable.

Studio verifies embedded image bytes against SHA-256 and compares their digest records, so repeated images need bytes only once. The CLI resolves shared reference bytes by digest. Structural undo snapshots and retired frames retain their image dependencies. Browser exports are restored in memory without relying on existing browser media. Disk checks use the separate media store. The restore report compares the incoming data and saved copy to the source map. A section mismatch is advisory. Invalid required media still prevents a complete import. Legacy files lack independent evidence of the original content. A checksum can reveal accidental changes but cannot authenticate the author of a file.

## Backups

Choose Settings → Export project. Store the JSON privately in Drive or open it directly on another device. For an existing clean private Git checkout, the following creates a new snapshot commit locally. Inspect the remote and its visibility yourself before pushing. Each snapshot includes embedded images and can be large.

**Restore project** accepts a portable export alone. For a disk revision copied off the server, select its `project.json` together with every file from the project's `media/` directory. Only files named by their digest are used. Studio checks type, size and digest and imports nothing until every image listed is present and intact, or already stored in this browser. An image record with a Drive ID needs no file: its link stands in for the bytes, so the metadata-only pack form still restores alone, exports and saves to disk. A disk save keeps such records as they are and uploads their bytes only when this browser has them.

```sh
python studio.py snapshot ../private/project.studio.json ../private/story-vault
```

## Rendering

**Manual** works entirely in the browser. Copy the prompt, attach references in the displayed order in your preferred tool and import the resulting image in Storyboard → Editor. The queue is a plan. Provider preferences travel with exports. Explicit CLI arguments determine what runs.

**CLI rendering** works the same way for every provider. Choose Settings → Export project, then name a frame and a new take ID. The provider defaults to the project's render preference in Settings; `--provider` overrides it. Use a separate private state directory per project. Receipts and downloaded takes (`take-F001-v1-01.png`) are written there.

```sh
python studio_render.py F001 v1 --project ../private/project.studio.json --state ../private/state
```

That default `check` action runs offline. It validates the prompt, @image tags, slot order and reference hashes, and sends nothing. Add `--action submit` to send the request. That uploads the references and can incur a charge. Then import the downloaded image in Storyboard → Editor for review. Repeating a submit for the same take is refused; use a new take ID for a new render. After a timeout or lost connection, use `--action resume` for a known SpicyAPI task, or check provider records and use `--action retry`. A retry resends the identical request, and SpicyAPI's idempotency key means a replay is never charged twice.

**SpicyAPI** (`spicy`) is the default. Put SPICYAPI_API_KEY in your shell environment. It renders Seedream 5.5 Edit at 16:9, 3k, PNG and needs at least one reference. Submissions go straight to createTask, and the held amount is printed and saved in the receipt. Spend caps on your SpicyAPI key are the simplest budget guard. Quoting is optional: run `--action quote` to see the exact price first, then `--action submit --ceiling "$MAX_USD"` to bind the task to that quote and maximum. A quote expires after five minutes.

**Reference images.** SpicyAPI can also create character, location and prop references. With only `--prompt` it uses Seedream 5.5 Text-to-Image, for subjects that do not exist yet: a new face master, a location plate, a prop. Add `--input FILE` once per `@imageN` tag, in slot order, to build from existing images with Seedream 5.5 Edit: a wardrobe reference from its face master, or a creature form from its pelt. The prompt's tags must match the inputs exactly. Inputs are hashed, uploaded once per SHA-256 and recorded in the receipt. The default `check` sends nothing; `--action submit` generates the image as `ref-ASSET-TAKE-01.png` in the state directory, with `resume` and `retry` working as for scenes. Add the result in Studio with **Assets → Reference images → Upload take**. That adds a take and does not select it. Use 3:4 for character sheets and 16:9 for locations. In the project file, each asset may also carry `need`, `records`, `purpose`, `framing`, `role`, `look`, `lighting`, `angle`, `preset`, `prompt` (`text` and `provenance`), `depends`, `takes`, `master`, `selected`, `locked`, `archived` and `decisions`. An alternate-look need id ends in the SHA-256 of the full timeline and look name, so two long or non-Latin names stay distinct. A frame input may carry `digest`, the master hash it was bound with. Instead of `asset`, a frame input may carry `previous`: `{frame, version, digest}` for an earlier frame's selected take. The CLI sends it in its slot after checking that the earlier frame still selects that version with that digest and that the export embeds the image; otherwise it stops with Changed previous frame. A frame may also carry `prompt_source` (`provenance` manual, brief or rewrite, `version`, `job`, `instruction`), `prompts` (earlier versions), `render`, `review` flags, `brief` for a frame without a plan, `locked`, `structure` and `merged` history. Takes may carry `prompt`, `inputs`, `settings`, `upload`, `cost`, `created` and `origin`. After a split inside a line, `sourceStart` and `sourceEnd` hold the character offsets where each half begins and ends, so each excerpt shows only its own text; they must be non-negative integers. An unlock that removed a pin records `unpinned: true`. The project's `storyboard.aliases` maps a merged frame ID to the frame and versions that replaced it. Older assets that are only an image still open: Studio treats that image as take `v1` and as the master.

```sh
python studio_render.py reference L01-A v1 --state ../private/state --aspect 16:9 \
  --prompt "Unoccupied photorealistic 16:9 view of a fishing harbor at dawn ..." --action submit
python studio_render.py reference C01-W1 v1 --state ../private/state --input refs/C01-F.png \
  --prompt "Use @image1 for Ilse's exact facial identity and hair. Knees-up portrait ..." --action submit
```

**NanoGPT** (`nano`) and **custom** OpenAI-compatible services take `--model`. Configure NANOGPT_API_KEY for nano, or STUDIO_ENDPOINT (HTTPS) and STUDIO_API_KEY for custom. The endpoint must accept model, prompt, n and input_references as data URLs and return data[0].url or data[0].b64_json. These have no quote step.

The older SpicyAPI packet form still works without `--project`: `studio.py unpack` the export, then pass `--manifest`, `--assets` and `--files` from the packet.

### Adding a provider

Providers live in [studio_providers.py](studio_providers.py). Subclass `Provider`, implement `run(project, frame_id, args)` and add an instance to `PROVIDERS`. `references()` gives the validated prompt and verified reference bytes in slot order, and `store()` writes a verified output. Map a Settings name in `PREFERENCES` and add it to the Settings list in web/studio.js to make it selectable. A service that speaks the OpenAI-compatible JSON shape above needs only one `OpenAICompatible(...)` line. Services with a different request shape, such as multipart image edits, need their own `run`. Add a mock-transport test in tests/providers.py.

## Initialize a portable production checkout

Use a UTF-8 manuscript already stored in a private Drive folder. Set FOLDER_ID and FILE_ID to that folder and its manuscript. The initializer seeds one scene per chapter, copies the workflow, and preserves the manuscript. The browser's quick-start planner instead creates one draft per nonempty line.

```sh
S=.agents/skills/visual-novel-illustrator
python "$S/repository/init.py" ../private/new ../private/story.txt "New story" "$FOLDER_ID" "$FILE_ID"
cd ../private/new
python .vn/vn.py build
python .vn/vn.py validate
```

See [the production guide](.agents/skills/visual-novel-illustrator/repository/GUIDE.md) for dashboard patches, checksums, validation and releases.

### Assistant workspace

The first Send uses the existing staged disk publisher before submitting the turn. Only Send contacts the text model. Opening the panel can retrieve a model catalog and local capabilities. An unlinked project uses `GET /api/assistant/capabilities`. A browser without the server retains manual editing, reading and both exports.
