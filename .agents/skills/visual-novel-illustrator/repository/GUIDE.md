# Visual Novel Illustrator 2.0 · Production repository
 
**Drive edition** · See DRIVE.md for live editing, synchronization and recovery. For connected projects the live sheet is authoritative. The offline workflow below is for standalone checkouts.

## Android

Open START-HERE.pdf in Drive for linked navigation. Download START-HERE.html, then open it in a browser with JavaScript enabled. Its search, reader, prompt editor and previews work locally. Tap an input label or frame button for the full original. Drive access is required for originals. Use Drafts → Download edits before leaving the tab. Keep these files private. The dashboard contains manuscript text and small previews.

## Working copy

Use the ZIP for an ordinary checkout or clone the self-contained Git bundle on Debian or Termux. Keep the working tree in private app storage. Replace the filename with your downloaded bundle name.

```sh
git clone Example.bundle Example
cd Example
git remote remove origin
python3 .vn/vn.py inventory
python3 .vn/vn.py validate
```

The inventory and offline validation use only Python 3.11+ standard libraries. For rebuilding, install the dependencies in .vn/requirements.txt inside a virtual environment on Debian. Apply an exported patch from outside the repository. Review the diff before committing.

```sh
python3 -m venv ../vn-env
. ../vn-env/bin/activate
python -m pip install -r .vn/requirements.txt
python .vn/vn.py apply ../edits.json
python .vn/vn.py validate
git status --short
```

Applying edits checks project ID, exact base prompt and image tags first. It archives the prior prompt, keeps selected render records, flags changed generated work for revision, and rebuilds. The source link in the dashboard is the imported source. Current editable text is in prompt.md. To change bindings and text together edit both source files, then run build and validate. The CLI does not write to Drive. To publish a refresh replace existing dashboard and report contents by Drive ID and verify their checksums. Preserve old bundles as releases.

## Source and derivatives

- project.yaml carries independent schema, project and skill versions. YAML files use the JSON subset for portability. The original manuscript is byte-preserved. Source lines are one-based physical lines. Insertion offsets count Unicode characters through the anchor, excluding any source line-number prefix. Equal lines with different offsets are allowed.
- 02_References/reference-registry.json binds stable logical IDs to original Drive IDs, roles, paths and SHA-256. Frame IDs and historical edit bases can also appear as inputs. Character directories, thumbnails and role lists are derived. A shared image is represented by one registry ID. Body references use links only in dashboards.
- 03_Chapters/CHxx/frames/ID holds frame.yaml, one editable fenced block in prompt.md, revisions, generation metadata and master.json when selected. Use the existing ID convention. The order integer controls sequence. Keep draft inputs distinct from recorded generation inputs.
- Media stays in the original Drive folders. The Git tree stores pointers, metadata and previews. Do not delete the source folders. The import inventory is a snapshot, not a live synchronization service. One imported generation means the original take history was unavailable. Unknown model, cost or approval remains unknown.
- 04_Continuity and 05_Production are rebuilt alongside README, TODO, chapter indexes, contact sheets, HTML and PDF. SHA-256 covers the working tree except Git internals, caches, ZIPs, bundles and the checksum file itself. Run validate before rebuilding to detect drift. Pass --source-only to check edited records before build. Run build --cache /absolute/path and validate --cache /absolute/path with original images stored under their SHA-256 to decode and recheck media. Without a cache validation compares records to the snapshot. Check actual permissions and new remote changes separately.
- 06_Exports is for publication outputs. 07_Archive keeps previous material and import evidence. The dashboard reader is a preview. No final release is assumed.

## New projects

Run python init.py DEST MANUSCRIPT TITLE SOURCE_FOLDER_ID MANUSCRIPT_FILE_ID from the toolkit. A fresh project starts with a single planned passage per chapter. Use a plain UTF-8 source with Chapter 1, Chapter 2 headings on separate lines. Split the passage records as editorial decisions are made. Set characters and registry IDs before adding bindings. Run python .vn/vn.py build and python .vn/vn.py validate from the root. See schemas and templates.

## Legacy migration

Use a fresh destination for initial imports. Preserve the original and verify hashes before migration.

## Private Git hosting

A Git bundle can be cloned without a GitHub login. If connecting a remote later, confirm its private visibility and review historical content before pushing. Repository history contains the manuscript, prompts and previews. Never push it to a public repository.

## Register a take

After checking the original Drive file against the local image, use python .vn/record.py FRAME LOCAL_IMAGE DRIVE_ID --model MODEL to add an unselected generation. Add --select to replace the current pointer and reset review to pending. The command records the current prompt and input order. Keep the previous original and generation file. The tool records Drive IDs, without authenticating or uploading files. Run validation again before committing.

## Release checks

Run python .vn/selftest.py to exercise a disposable two-chapter fixture. Run python .vn/vn.py inventory and python .vn/vn.py validate in the actual project. After a deliberate source edit, use validate --source-only before build. If a check fails, resolve it at its source. Never edit hashes to make checks pass. Keep unrelated work outside the working tree.
