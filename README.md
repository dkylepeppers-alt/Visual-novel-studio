# Visual Novel Studio

A mobile-first workspace for turning a manuscript into an illustrated story. Read scenes in order, see the reference images for missing frames, edit prompts and compare takes. Use a browser alone or take the project into a private production repository.

**[Start here on Android](START-HERE.md)** · [Assistant entry point](AGENTS.md) · [Storage and rendering](TOOLS.md) · [Portable workflow](.agents/skills/visual-novel-illustrator/SKILL.md) · [Manuscript pre-processor](.agents/skills/manuscript-preprocessor/SKILL.md)

## Generating a batch

With the local server connected, open **Storyboard** or **Assets → Reference images**. Save your prompts, then choose **Select** or **Select missing**. Check the providers, models and blocked items. **Get estimates** is optional and can upload reference images to SpicyAPI. **Submit batch** starts the ready items in order. The server keeps working after the tab closes. Reopen the same browser project to collect takes. Collection retries after a connection failure and keeps an open batch selection and its estimates intact.

**Queue** shows progress, estimates and reported charges by batch and model. Pause or cancel pending items here. Sent requests continue. A batch can contain up to 128 MiB of JSON including encoded images.

## Recovering an image request

On the local server, **Queue** keeps unresolved image requests visible even after 100 newer jobs. Reopen the original project. Check the existing task or recover the saved result there. Studio blocks another generation for that frame or reference until the result is complete or you establish that the request ended without a charge. Expand **Project jobs** to see reported costs across the full job history.

## Local server with disk projects

See the [integration roadmap](docs/INTEGRATION-PLAN.md). Phase specifications include [1B disk layout](docs/PHASE-1B.md), [5 references](docs/PHASE-5.md), [6 scene production](docs/PHASE-6.md), [7 queue and costs](docs/PHASE-7.md), [8 reader and export](docs/PHASE-8.md), [9 migration](docs/PHASE-9.md) and [10 assistant](docs/PHASE-10.md). The [Phase 11 plan](docs/PHASE-11.md) for an Assistant-first layout is awaiting review. The local server adds optional disk snapshots. The browser still saves edits in IndexedDB. A generation button sends the indicated material to the selected provider immediately. Saving and importing do not submit jobs.

In Debian PRoot with Python 3.11+ and venv available, run these commands from the repository root. Stop the static server first to keep the same address and browser library.

```sh
python3 -m venv ~/.venvs/vns
~/.venvs/vns/bin/python -m pip install -r server-requirements.txt
~/.venvs/vns/bin/python studio_server.py
```

For subsequent launches only the last command is needed. Open the private link printed in the terminal. It points to `open.html`, which removes this Studio's offline copy and then loads the current version, so an update never opens a stale cached app. Studio removes the token from the address bar and keeps it in session storage. Keep the link private. A plain visit without a session still works in browser-only mode.

By default the token changes on every start. To keep one link you can bookmark, add `--token-file ~/.config/visual-novel-studio/session-token` or set `VNS_TOKEN_FILE`. The first start creates the file with a random token readable only by you. Later starts reuse it. Studio refuses a file inside the checkout, one other users can read or one without a valid token. Delete the file and restart to issue a new link, for example if the old one was shared.

- **Library → Move library to disk** previews selected projects, checks images and verifies saved copies. Browser projects stay in place. Linked projects offer **Save revision**. Retrying a failed verification checks the same published copy.
- **Settings → Production directory** installs the assistant instructions and bundled skill after the first disk save. Use **Check for changes → Review** to reconcile [external changes](TOOLS.md#external-changes). External takes leave the master and approvals intact. Later visits show the path. Use **Update skill** to replace the bundle and **Preview take** to inspect incoming images before applying them.
- **Settings → Save to disk** creates a project. Use **Save revision** after edits. **Save as new project** creates an independent copy. Each save uploads only the PNG, JPEG and WebP images the server does not already hold, then the project JSON with image digests in their place.
- **Library → Disk projects → List disk projects → Open copy** creates a new browser copy linked to that revision on this browser and server library. The text opens first and images download into the browser as they arrive. Reopen the browser copy to continue editing. A stale revision cannot overwrite a newer one.
- **Library → Disk projects → List disk projects → Delete** removes a disk project from the server after you confirm: every revision, its images, its readable projections and any other file in its project folder, including files added outside Studio. It cannot be undone. Studio refuses while a job for the project is queued, running, paused or unresolved, while an Assistant request on it is running, or if the project was saved again since you listed it. Browser copies stay and are unlinked on this device. Job history stays. A browser elsewhere that still links to the deleted project gets an error on Save revision. Use **Save as new project** there.
- **Settings → Disk storage → Check disk storage** shows revisions, image files, size on disk and files changed outside Studio. **Remove unused media** first lists files no revision uses, then **Delete** removes them. Nothing is deleted automatically.
- Each changed revision stores a JSON snapshot up to 128 MiB, without raster images. Images are stored once per project as files up to 25 MB. SVG images from older projects stay embedded unchanged. New SVG uploads are refused. Drive links remain links.

The default private home is `~/.local/share/visual-novel-studio`. Change it with `--home` or `VNS_HOME`. Keep it outside the checkout. SQLite in `studio.sqlite3` tracks the current revision and SHA-256 digest. Under `projects/<id>/`, the initial text lives at `manuscript/original.md`, snapshots at `revisions/<digest>/project.json` and images at `media/<sha256>`. SQLite publishes a revision after its images and file are written. Interrupted writes can leave unreferenced files. Stop the server and copy the SQLite database and projects directory together for a project backup. A complete home backup may also contain private provider keys. Treat revision and media files as read-only. The other files in the project directory are [readable projections](TOOLS.md#disk-project-directory) that Studio regenerates. **Restore project** imports an individual snapshot only together with the files from its `media/` directory. It checks every image and imports nothing if one is missing or damaged. Images listed with a Drive ID, as `studio.py pack` writes without `--cache`, need no file. Use **Export project** for a single portable file with locally stored images. Drive links still require access to their targets.

The server binds to 127.0.0.1 on port 8080 by default. Changing `--port` changes browser storage origin. The launch token and server keys are excluded from project exports.

## Project assistant

Open an existing project to start in Assistant. Use the title to switch projects or return to Library. Queue shows unresolved jobs, and Settings holds both exports. At 900 CSS pixels or wider, collapse or expand the Assistant beside your work. The first Send on an unlinked browser copy saves it to local disk first.

For the optional project assistant, install Node.js 22.19+ alongside Python in Debian. From the repository root run `npm ci --prefix assistant --ignore-scripts`. Start the local server as above and connect a provider in **Settings → Connections**. Open **Assistant**. Pick the Assistant's provider and model at the top of the panel: Claude, ChatGPT and Grok come first, each by subscription CLI or API key, then NanoGPT, SpicyAPI and a custom endpoint. **Use this model** saves it server-wide and keeps the draft and scope in place. Enter a model ID for an API connection. A subscription CLI can use its default. After switching models, reselect any images to share. An unconnected choice offers **Connect…**, which opens its card in Settings. Subscription CLIs are text-only, so image inspection needs an API connection with a vision model. Choose bundled guidance, reference facts and individual images for a compatible Assistant model. Select chapters or individual frames, choose storyboard density, check production issues locally and restrict Agent to chosen fields and operations. [Using Assistant](START-HERE.md#assistant) covers selection, edits and undo. The optional Generate new takes controls use the configured image profiles and persistent queue. Sending a request can incur provider charges. Larger selections run in segments. Reopen Assistant after a disconnect to inspect progress, interrupted submissions and job receipts. Use Load older conversations to find an earlier thread. See [Phase 10 verification](docs/PHASE-10.md#verification-on-this-branch) for offline checks.

## Provider settings

Open the server link and choose **Settings** in Library or **Settings** in a project. One page holds Connections, Assistant and text, Images, Jobs, the project's own settings and Appearance. **Connections** has a card for Claude, ChatGPT, Grok, NanoGPT, SpicyAPI and Custom endpoint. Claude, ChatGPT and Grok each offer a subscription CLI (Claude Code, Codex, Grok CLI) and an API key (Anthropic, OpenAI, xAI). Use **Test sign-in** or **Test connection** for account checks and model suggestions. **Assistant and text** sets the Assistant profile, which also runs manuscript analysis, and the prompt-rewrite profile, which follows the Assistant unless **Same as Assistant** is cleared. A capability line shows whether the chosen model reads images. **Load models** fills a native dropdown for the selected provider with text models or image models, matching the task. Custom models with unknown output types appear in both lists. You can also type a model ID. **Save settings** stores server-wide defaults. Leaving with unsaved changes asks first, including when reopening a published copy. Studio also requests a browser warning on reload or close. Settings saved before Phase 11A keep their analysis model as the Assistant model and keep their own prompt-writing profile. See [connection setup, key storage and job recovery](TOOLS.md#provider-settings).

Studio encrypts `providers.json` on first server startup after upgrading. Protect and back up the master key separately at `~/.config/visual-novel-studio/master.key` or the path set by `VNS_KEY_FILE`. Keep the key outside the checkout and server data directory. Update dependencies with the install command above before restarting. Environment keys stay in the server environment.

## Generate in Studio

Story → Analysis shows the latest manuscript request, elapsed time and errors even after 100 newer prompt or image requests. Cancel analysis stops local processing. A provider may still charge for a submitted request.

| Location | Action | Result |
| --- | --- | --- |
| Story | Structured analysis | Resumable multi-request extraction, source evidence, relationships and continuity. Save production draft keeps the draft. Preview changes, then Commit to production records. |
| Story | Analyze manuscript | Editable production notes. Save analysis keeps the original manuscript intact. |
| Storyboard → Plan illustrations | Suggest beats | Structured analysis of the planner scope for beats and anchors only, with your instruction. Commit the draft, then preview the plan. |
| Assets → Reference images | Draft prompt | Editable prompt from the reference evidence, using the text profile |
| Assets → Reference images | Generate reference | One new take on that reference. The master stays until you select it |
| Assets → Reference images | Upload take | One new take from a PNG, JPEG or WebP file. The master stays until you select it |
| Storyboard → Editor → Prompt | Draft prompt | Draft beside the prompt from the passage, title, notes, brief, bindings and continuity, using the text profile. **Use draft** replaces the prompt. |
| Storyboard → Editor → Prompt | Rewrite | Draft beside the prompt that follows your typed instruction. **Use draft** replaces the prompt. |
| Storyboard → Editor → Render | Get estimate | SpicyAPI quote for the saved scene. Creates no task. Other providers show no estimate. |
| Storyboard → Editor → Render | Generate scene | New take recording the prompt version, inputs, settings and reported cost. The current master is preserved |
| Queue | Refresh jobs | Reported job costs by model, saved results, recovery and provider checks for unresolved images |

Planning illustrations runs locally and sends nothing. Get estimate uploads the scene's references to SpicyAPI to price the request. Structured analysis sends one segment at a time and can make several calls including [bounded repairs](TOOLS.md#structured-analysis). The other generation actions each start one job. There is no spending check, quote requirement or second confirmation. The provider can charge for use. Studio never automatically resubmits an uncertain generation request. See [the Android guide](START-HERE.md) and [provider compatibility](TOOLS.md#running-jobs).

## Browser-only mode

From the repository root, with Python 3 installed, run

```sh
python3 -m http.server 8080 --bind 127.0.0.1 --directory web
```

Open [localhost](http://127.0.0.1:8080/). Choose **Import manuscript** for one or more UTF-8 Markdown or text files, **New story** to paste text, or **Try demo** for *The Last Signal*. Use **Restore project (.json)** for Studio exports or frame lists. The browser app requires no accounts, API keys, dependencies or build step. The service worker caches the application shell after the first load. Projects live in IndexedDB on that origin. **Delete story** on a Library card removes that browser copy after you confirm, together with images no other story in the browser uses. Disk copies, exported files and server job history stay. Studio refuses while the story has queued, running, paused or unresolved jobs, and offline when it has submitted work the server has not been asked about. Committed production records open read-only here. Reviewing and changing them needs the local server.

## Workspace

Open a project to show five tabs. They sit along the bottom on phones and the top on screens wider than 950 CSS pixels. Use **Settings → Appearance** to switch between Auto, Light and Dark. Auto follows your device. The choice stays in this browser.

| Destination | What you can do |
| --- | --- |
| Library | Import a manuscript, restore a JSON copy, reopen or delete a story or browse and delete connected disk projects |
| Story | Manuscript, Story bible, Timeline, Issues and Analysis. Inspect passages, correct boundaries, revise the manuscript, resolve continuity issues and export the hand-off. Use Scene index to jump to an illustration editor. |
| Assets | Review production records in Characters, Locations, Wardrobes and Objects. **Reference images** builds masters for the reference plan: draft a prompt, upload or generate a take, compare takes, select a master, lock it and record approval. Dependent references wait for an approved master. |
| Storyboard | Inspect missing shots and move illustrations between manuscript anchors. **Plan illustrations** proposes frames for a chapter, passage range or the whole manuscript at Sparse, Balanced, Detailed or Custom density, with exact placements, shot briefs and reference dependencies. Apply selected changes together and undo them later. Each card’s **⋯** menu offers **Move anchor**, **Split frame**, **Merge with next** and **Lock** or **Unlock**, previewed first and undoable. Approved, locked or pinned frames need **Unlock** first. Merging frames with possible server work requires a connection. Undo keeps subsequent renders and edits. |
| Storyboard → Editor | One frame from brief to master. The header shows ID, chapter, scene, excerpt, the insertion point and review flags. **Brief** edits the shot brief and each visible person's expression and gaze. **References** offers **Resolve plan**, **Attach previous frame**, Move up and Move down. **Prompt** keeps provenance and earlier versions. **Render** saves provider, model, aspect, resolution (fixed pixel size on OpenAI) and options for this scene, flags provider limits and adds external renders up to 25 MB. **Takes** selects the master and records approval. |
| Reader | Open Options to jump to a chapter, resize text or view alternate takes without changing the selected master |
| Queue | Check jobs and recover results or plan missing frames for the CLI |
| Storyboard → History | Compare two takes, select a master and record a human decision |
| Story → Issues | Check missing masters, empty text, tags, reference bindings and **Reference updated · review** after a master change |
| Settings | Connections and models when connected, render preference, backup export, disk revisions and appearance |
| Settings → Export project | Check the saved project in memory and download a portable JSON backup |
| Settings → Export reading copy | Download a single offline HTML story containing prose and selected illustrations |

Image controls include the illustration description. Tap a local illustration for a full-screen preview. The enlarged image itself has no additional action. In Editor and History, swipe left or right across the scene or use Previous and Next. Repeated swipes are processed in order after pending saves. History offers **Compare takes** when at least two takes exist. Choose either version in each panel. Rotate to landscape for side-by-side comparison. Close the preview before changing the master.

## Hosting

For Docker, build and serve the static app locally.

```sh
docker build -t vn-studio .
docker run --rm -p 127.0.0.1:8080:80 vn-studio
```

For GitHub Pages, use **Settings → Pages → GitHub Actions** then **Actions → Deploy the Studio app to Pages → Run workflow** on main. The app uses relative paths. Any HTTPS static host serving that directory works. Keep private projects, secrets and backups outside the served directory. Hosting is optional.

## Scope of this release

This is the first standalone release. The browser works on private copies. The companion tools import verified media, overlay live sheet text, save separate Git snapshots and handle provider requests. There is no background cloud sync or automatic publication. Images are stored once per device by SHA-256, apart from the project text, so edits stay fast as takes accumulate. Exports embed each image once and can still be large. For large collections, import metadata with Drive links first. The demo uses original vector illustrations. Use real PNG, JPEG or WebP references for provider jobs.

## Reading and restoring

Choose **Settings → Export reading copy** to share the illustrated story. Open `reading-copy.html` locally in a browser. It contains the title, prose and selected masters. The copy has no scripts or editing data. Each selected image must be available on the device. A Drive link by itself cannot supply image bytes.

Choose **Settings → Export project** to keep editing. Restore reports apply only to the revision you opened and disappear after a saved edit. **Check export** compares a temporary restore with the saved project before downloading `project.studio.json`. Review any differences before replacing another backup. **Library → Restore project (.json)** opens a new copy and checks the source digests when available. Older files can only be checked against their own imported content.

## Development

**Required for every implementation PR** — update [the roadmap](docs/INTEGRATION-PLAN.md) and all affected guides alongside the code, including fixes. Follow the [documentation checklist](AGENTS.md#required-roadmap-and-documentation-updates).

Python 3.11+ on Linux or Debian is recommended for the production tools. Run from a fresh virtual environment.

```sh
python -m pip install -r requirements.txt playwright
python -m playwright install chromium --only-shell
S=.agents/skills/visual-novel-illustrator
python "$S/repository/selftest.py"
python -m unittest discover -s "$S/scripts"
python -m unittest discover -s .agents/skills/manuscript-preprocessor/scripts
python tests/check.py
python tests/launch.py --browser
node tests/manuscript.mjs
python tests/providers.py
python tests/disk.py --browser
node tests/production.mjs
node tests/references.mjs
node tests/storyboard.mjs
node tests/scenes.mjs
python studio_skill.py --check
python tests/analysis.py
python tests/production.py
python tests/review.py
python tests/references.py
python tests/mobile.py
python tests/storyboard.py
python tests/scenes.py
python tests/batches.py
python tests/reader.py
python tests/library.py
python tests/external.py
npm ci --prefix assistant --ignore-scripts
python tests/assistant.py
```

On the phone, run `python tests/proot.py` in Debian PRoot after the setup above. It skips the browser suites, which CI covers, checks the ARM64 toolchain, runs the server suites and kills real server processes during mock submissions, Pi turns and disk saves. The report is written outside the checkout, to `~/vns-proot-<time>.md` by default, and ends with the manual checks for the Android browser.

Tests use a loopback HTTPS fixture, mock provider responses and disposable projects. The HTTPS fixture needs the openssl command. The [blank template](web/blank.json) and [demo](web/example.json) document the JSON format. After editing the bundled skill, run `python studio_skill.py` to rebuild the planner rules in web/ and commit the result. The [MIT license](LICENSE) covers the distributed software and example. Keep personal work in its own repository.
