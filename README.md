# Visual Novel Studio

A mobile-first workspace for turning a manuscript into an illustrated story. Read scenes in order, see the reference images for missing frames, edit prompts and compare takes. Use a browser alone or take the project into a private production repository.

**[Start here on Android](START-HERE.md)** · [Assistant entry point](AGENTS.md) · [Storage and rendering](TOOLS.md) · [Portable workflow](.agents/skills/visual-novel-illustrator/SKILL.md)

## Local server with disk projects

See the [integration roadmap](docs/INTEGRATION-PLAN.md). Phase 1 adds optional disk snapshots. The browser still saves edits in IndexedDB. No images or manuscripts go to a provider through this server.

In Debian PRoot with Python 3.11+ and venv available, run these commands from the repository root. Stop the static server first to keep the same address and browser library.

```sh
python3 -m venv ~/.venvs/vns
~/.venvs/vns/bin/python -m pip install -r server-requirements.txt
~/.venvs/vns/bin/python studio_server.py
```

For subsequent launches only the last command is needed. Open the private link printed in the terminal. The random token changes on restart. Studio removes it from the address bar and keeps it in session storage. Keep the link private. If an older cached app opens, reload after the update and reopen the link. A plain visit without a session still works in browser-only mode.

- **Settings → Save to disk** creates a project with embedded media from the existing export. Use **Save revision** after edits. **Save as new project** creates an independent copy.
- **Library → Disk projects → List disk projects → Open copy** creates a new browser copy linked to that revision in this tab. After closing the tab, reopen from Disk projects to continue updating it. A stale revision cannot overwrite a newer one.
- Each changed revision stores a complete JSON snapshot up to 128 MiB, including images. Large projects can consume significant memory and storage. Drive links remain links. Keep using Export project for larger backups and copies off this device.

The default private home is `~/.local/share/visual-novel-studio`. Change it with `--home` or `VNS_HOME`. Keep it outside the checkout. SQLite in `studio.sqlite3` tracks the current revision and SHA-256 digest. Under `projects/<id>/`, the initial text lives at `manuscript/original.md` and snapshots at `revisions/<digest>/project.json`. SQLite publishes a revision after the file is written. Interrupted writes can leave unreferenced files. Stop the server and copy the entire home for a full backup. Treat revision files as read-only. Individual snapshots can also be imported through Restore project.

The server binds to 127.0.0.1 on port 8080 by default. Changing `--port` changes browser storage origin. Settings shows only whether the server environment contains `NANOGPT_API_KEY` or `SPICYAPI_API_KEY`. Neither is required. The launch token and server keys are excluded from exports.

## Browser-only mode

From the repository root, with Python 3 installed, run

```sh
python3 -m http.server 8080 --bind 127.0.0.1 --directory web
```

Open [localhost](http://127.0.0.1:8080/). Choose **Import manuscript** for a Markdown or text file, **New story** to paste text, or **Try demo** for *The Last Signal*. Use **Restore project (.json)** for Studio exports or frame lists. The browser app requires no accounts, API keys, dependencies or build step. The service worker caches the application shell after the first load. Projects live in IndexedDB on that origin.

| Workspace | What you can do |
| --- | --- |
| Library | Create, import and reopen projects |
| Reader | Read the manuscript with illustrations at their anchors |
| Storyboard | Inspect missing shots and swap neighboring illustration placements |
| Scenes | Save prompts, notes and optional takes together, up to 25 MB per image |
| References | Add reusable assets and trace where each appears |
| Queue | Plan missing frames in order and export work for the companion CLI |
| History | Compare takes, select a master and record a human decision |
| Diagnostics | Check missing masters, empty text, tags and reference bindings |
| Settings | Choose a provider preference and export a backup |

## Hosting

For Docker, build and serve the static app locally.

```sh
docker build -t vn-studio .
docker run --rm -p 127.0.0.1:8080:80 vn-studio
```

For GitHub Pages, use **Settings → Pages → GitHub Actions** then **Actions → Deploy the Studio app to Pages → Run workflow** on main. The app uses relative paths. Any HTTPS static host serving that directory works. Keep private projects, secrets and backups outside the served directory. Hosting is optional.

## Scope of this release

This is the first standalone release. The browser works on private copies. The companion tools import verified media, overlay live sheet text, save separate Git snapshots and handle provider requests. There is no background cloud sync, browser billing, hosted account or automatic publication. Images are stored once per device by SHA-256, apart from the project text, so edits stay fast as takes accumulate. Exports embed each image once and can still be large. For large collections, import metadata with Drive links first. The demo uses original vector illustrations. Use real PNG, JPEG or WebP references for provider jobs.

## Development

Python 3.11+ on Linux or Debian is recommended for the production tools. Run from a fresh virtual environment.

```sh
python -m pip install -r requirements.txt playwright
python -m playwright install chromium --only-shell
S=.agents/skills/visual-novel-illustrator
python "$S/repository/selftest.py"
python -m unittest discover -s "$S/scripts"
python tests/check.py
python tests/providers.py
python tests/mobile.py
```

Tests use mock provider responses and disposable projects. The [blank template](web/blank.json) and [demo](web/example.json) document the JSON format. The [MIT license](LICENSE) covers the distributed software and example. Keep personal work in its own repository.
