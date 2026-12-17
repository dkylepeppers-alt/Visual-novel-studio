# Visual Novel Studio

A mobile-first workspace for turning a manuscript into an illustrated story. Read scenes in order, see the reference images for missing frames, edit prompts and compare takes. Use a browser alone or take the project into a private production repository.

**[Start here on Android](START-HERE.md)** · [Assistant entry point](AGENTS.md) · [Storage and rendering](TOOLS.md) · [Portable workflow](.agents/skills/visual-novel-illustrator/SKILL.md)

## Run it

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
