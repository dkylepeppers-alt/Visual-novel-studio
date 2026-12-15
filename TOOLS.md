# Private project bridge

Run Python commands from the Studio checkout after installing requirements.txt. Use a separate, trusted private directory for all project files. Only the web directory belongs on a static server.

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

## Backups

Export from Settings. Store the JSON privately in Drive or open it directly on another device. For an existing clean private Git checkout, the following creates a new snapshot commit locally. Inspect the remote and its visibility yourself before pushing. Each snapshot includes embedded images and can be large.

```sh
python studio.py snapshot ../private/project.studio.json ../private/story-vault
```

## Rendering

**Manual** works entirely in the browser. Copy the prompt, attach references in the displayed order in your preferred tool and import the resulting image in Scenes. The queue is a plan. Provider preferences travel with exports. Explicit CLI arguments determine what runs.

**SpicyAPI** is the default CLI backend. Put SPICYAPI_API_KEY in your shell environment. Use your own embedded raster references, sequential @image tags, and a separate state directory per project. Unpack into a fresh directory. The quote step transmits the prompt and uploads uncached images. Check the quote before authorizing any paid submission.

```sh
python studio.py unpack ../private/project.studio.json ../private/packet
python studio_render.py F001 v1 --state ../private/state \
  --manifest ../private/packet/scene-manifest.json \
  --assets ../private/packet/asset-map.csv --files ../private/packet/cache
```

To submit, repeat the command with `--action submit --ceiling "$MAX_USD"`. Set MAX_USD to the maximum authorized amount first. Use `--action resume` for a known task. Check provider records before using `--action retry` on an uncertain submission. Keep the same state directory, frame and take. Do not submit a new job to retrieve an old result. Import the downloaded image for review.

**NanoGPT and compatible custom services** use a separate direct request with no quote step. Configure NANOGPT_API_KEY for nano, or STUDIO_ENDPOINT and STUDIO_API_KEY for custom. Use a trusted HTTPS endpoint accepting model, prompt, n and input_references as data URLs, returning data[0].url or data[0].b64_json. Check your model's support and cost first. The command below validates locally. Adding `--submit` sends a potentially billable request. Receipt and response files remain beside the private output. Review those before retrying after any failure.

```sh
python studio_render.py --provider nano --project ../private/project.studio.json \
  --model "$MODEL" --output ../private/new.png F001
```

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
