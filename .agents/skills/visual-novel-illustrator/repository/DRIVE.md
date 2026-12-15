# Live production • 2.1

The native Google Sheets library is the live editor. In a project tab, edit only the blue prompt and note cells. Save with the check mark. The Library tab recalculates immediately. The HTML file is an offline snapshot. Use Edit in Drive there to open the live cell. Local drafts do not save automatically. The PDF opens the current editor and the full files.

## What is synchronized

Column A carries the stable frame ID. B reflects master presence. C and D are prompt text and review notes. Write plain text. Keep the rows in order. Other columns are indexes. Editing C never changes the image. A changed prompt on an existing image sets revision required in the working tree and clears review checks. Every missing frame belongs in the production queue. Upload a new file only for an empty slot in 03 Frames. Use its exact ID followed by _master.png, for example F22_master.png. JPEG and WebP are also accepted. To replace an existing master, register a take instead of overwriting the file. Never assume approval from an upload.

Each project owns its own originals and media. 01 Source contains the original manuscript. 02 References contains active images. 03 Frames contains selected masters. 04 History preserves additional takes and alternates. Matching hashes reuse the selected file. Individual prompt text, roles, reference order, chapter sheets, render metadata, contact sheets, previews and manuscript indexes travel inside the working ZIP and Git bundle. References to pre-migration locations in older commits are historical.

## Refresh and recovery

The scheduled check detects live edits or new masters. It copies the live workbook into Library snapshots on change and keeps the preceding project bundle in Snapshots before publishing changed files. It does not delete old snapshots or grant permissions. Prompt edits and notes are read as data. Existing story text is never rewritten.

To recover, ask for a specific project and snapshot. Compare the saved workbook or prior bundle to the active version first. Restore selected C and D cells, or restore the entire prior release into a separate folder. Snapshot current state first and confirm before replacing live work. Avoid changing only a downloaded dashboard. The next refresh reads the live cells.

## Maintainer contract

Use a fresh working clone of the published bundle. Run the installed trusted live.py with a JSON input containing sheet, folder, rows (ordered cell arrays A through D), new (optional frame ID to drive and sha256 mapping) and cache (absolute path holding media files named by hash). The command verifies checksums and IDs before edits. A patch with unknown order, an emptied existing prompt or mismatched masters stops for review. Preserve the existing drive file IDs for published outputs. Check for concurrent changes and verify hashes after publishing. The live editor and this automation are separate from a downloaded ZIP.
