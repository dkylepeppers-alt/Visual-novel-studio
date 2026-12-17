# Start here

**For disk projects on Android**, follow the [Debian PRoot server setup](README.md#local-server-with-disk-projects). Open the terminal link, then use More → Settings → Save to disk. Edits remain in your browser until you save a revision.

## Connect providers on Android

1. Start the [local server](README.md#local-server-with-disk-projects) in Debian PRoot and open the printed link. Choose **Provider settings** in Library. Inside a project, use **More → Settings → Provider settings**.
2. In **Connections**, select ChatGPT, Claude or Grok CLI. Sign in with the indicated command in the same Debian environment and user account that runs Studio. Choose **Test connection**. For an API provider, enter the key or use an environment variable, save, then test.
3. In **Text**, choose providers and models separately for analysis and prompt writing. In **Images**, set reference and scene profiles, resolution and framing. For each task, select a provider, tap **Load models**, then pick a **Model** or type a **Model ID**. Use **Jobs** for concurrency and status-check retries. Tap **Save settings**. These preferences apply across projects.
4. Connection checks do not generate content. Back up the [encryption key](TOOLS.md#protecting-settings) separately.

## Analyze a complete manuscript

1. Check **Story → Manuscript outline** and correct chapter breaks before starting. Select the analysis provider under **More → Settings → Provider settings → Text**.
2. Open **Story → Structured analysis**. Choose Quick for highlights, Standard for regular coverage, Detailed for minor details or Custom for your instructions. Strict and Manual leave unverified details out. Assisted permits labeled inferences. Automatic asks for proposed visual details. These remain draft records.
3. Under **Analysis settings**, choose categories and set the model context to the window supported by your model. Leave room for instructions and the output limit configured in Text. Tap **Start structured analysis** once. If another tab changed provider settings, Studio refreshes the provider, model and output reserve while retaining your notes and analysis options. Check the new settings and tap Start again. The selected provider receives the story in segments. There may be multiple billable calls.
4. Keep the local server running. Return to the same browser project and open **Structured analysis** to check progress. **Pause analysis** and **Cancel analysis** take effect between requests. Resume a paused run. After an interruption check provider activity before tapping **Retry unfinished segment**. If settings changed, cancel and start again with the current profile.
5. Tap **Save production draft** before starting another run or moving devices. This replaces the project's previous machine draft. Tap **Preview changes** to see new records and added, changed, stale and removed facts against the committed records, then **Commit to production records**. A preview is used once. If records changed since the preview, preview again. Choose a record and open **Evidence** for the exact source quote. **Continuity by passage** shows ongoing traits for a timeline through a selected passage. Review flagged conflicts before relying on the draft. Production notes, illustration prompts and approved images remain separate.

Save a disk revision or export the project to carry the draft with you. The browser can reopen committed records offline, read-only.

## Review production records

Keep the local server running and open its link. Review and changes go through the server; without it, committed records stay readable.

1. **Story → Overview** counts records, open issues, stale citations and changed passages. Tap a count to open the filtered list.
2. In **Assets → Characters**, **Locations**, **Wardrobes** or **Objects**, open a record to edit fields, lock a field or the whole record, and tap **Save record**. Use **Approve**, **Reject**, **Remove** or **Restore**. Select several records for bulk actions or **Merge selected**. A merged record shows **Undo merge**. Select citations and tap **Split selected evidence** to move them to a new record. **Regenerate from citations** reanalyzes only that record's passages; a record without current citations needs **Analyze selected chapters** instead. Studio asks before an action discards unsaved field edits. **Open in text** shows the exact quote in the manuscript.
3. **Story → Issues** lists continuity conflicts. Choose **Accept as change**, **Keep earlier state** or **Dismiss**. **Story → Timeline** shows the state through a selected passage.
4. To revise the manuscript, open **Story → Manuscript → Edit manuscript**, then **Save manuscript revision**. Studio previews moved, stale and removed citations. Tap **Commit to production records**. Changed passages appear in **Chapters**; choose **Analyze changed passages** or select chapters and a category. Locked records, manual values and approvals stay. Illustrations whose lines changed show **Check anchor after manuscript revision** in Diagnostics.
5. **Assets → Reference images** lists the reference plan in order: priority, then character, wardrobe, location and object. Open a row for the evidence, dependencies and **Where used**. **Draft prompt** asks the text profile for an editable prompt. **Generate reference** and **Upload take** add a take and do not change the master. **Compare takes**, **Select master**, **Lock** and **Record approval** are separate. A build, wardrobe or alternate look stays blocked until each required master is selected and you have approved that exact take. **Story → Overview → Export hand-off** saves the vns-handoff/1 file for Phase 4. It requests no renders. An outline change can make a draft stale. Structured analysis does not generate illustrations.

## Generate from your phone

- **Story → Analyze manuscript** sends the manuscript to the selected text profile. Edit the notes and tap **Save analysis**. Production notes stay editable without the server; they are saved with the project and its exports.
- **Assets → Reference images → Draft prompt** sends the evidence for that reference to the text profile. Edit the result and tap **Save reference**. **Generate reference** sends that prompt, the framing preset and the approved masters it depends on, in order. A face, location or object has no required master unless you bind one. A build needs the face. A wardrobe needs the wearer's face, then build. An alternate look needs the base face, then the base build. The prompt's @image tags must match those slots. **Upload take** adds a PNG, JPEG or WebP file up to 25 MB. Neither action selects or approves the take. **Select master** and **Record approval** do that, and **Lock** blocks a later selection until you tap **Unlock**. The default SpicyAPI text-to-image model takes text only, so a reference with no dependencies must not contain @image tags. Generation needs the local server. Comparing takes works offline.
- **Scenes → Editor → Draft prompt** sends the passage, scene title, notes and binding labels. Edit the result. **Generate scene** sends the current prompt and ordered reference images. The default Seedream edit model needs at least one bound reference. Use matching @image1, @image2 tags. Expression and gaze belong in the prompt text; an imported binding with an expression, gaze or eyeline role blocks both actions until you remove it.
- **More → History** lets you choose a generated take as master. **More → Queue** shows recent jobs. Use **Open result** if you navigated away, already had text or lost the connection. For a known SpicyAPI task, **Resume download** checks the same task again.

If provider settings were saved in another window, the first tap reports it and loads them without clearing your edits. Check the provider shown and tap again. If they cannot be loaded, the previous settings stay in place and the next tap tries again. Generation starts on tap without a spending check. Some providers charge for each request. Save a new disk revision to include the updated project in your disk backup.

## Try browser-only mode on Android

In Termux, install Python and Git, then launch the local app.

```sh
pkg install python git
git clone https://github.com/dkylepeppers-alt/Visual-novel-studio.git
cd Visual-novel-studio
python -m http.server 8080 --bind 127.0.0.1 --directory web
```

Open [Studio on this phone](http://127.0.0.1:8080/) in Chrome. Tap **Try demo**. In **Scenes → Storyboard**, the first scene has references and an empty frame. The second has a selected take. Switch to **Reader** to see the story with the finished illustration. Tap it to enlarge. Check the last scene in **More → Diagnostics**. Use Chrome’s install or home screen option after the first load.

**Create your own.** Tap **Import manuscript** for one or more UTF-8 Markdown or text files, or **New story** to paste text. Use **Move up** to put files in reading order before editing the combined draft. Each file starts a chapter by default. Studio retains the original files in the project, including text removed from the draft. Backups include these originals.

**Check the outline.** After planning, open **Story → Manuscript outline**. Older browser projects can use **Build manuscript outline**. Choose a passage to see its text and source lines. Use **Start here** and **Save boundary** to start a chapter or narrative scene, continue the previous section or restore automatic detection. The first passage always starts a chapter. These changes leave illustration frames and production notes alone. The token count is a rough estimate. No provider runs during import or outline editing.

**Plan illustrations.** Check the title and scene count before tapping **Plan scenes**. The default groups wrapped lines into paragraphs separated by blank lines. Choose Markdown heading to group paragraphs under each # heading, or Nonempty line for one frame per line. Paragraph and heading modes use headings as scene titles and keep them in the manuscript. Heading mode only recognizes lines like `# Title` or `## Title` with a space after the marks. If the count shows one scene for a whole story, or one per paragraph, run the [manuscript pre-processor](.agents/skills/manuscript-preprocessor/SKILL.md) on the file first. It lists headings Studio misses, can propose likely scene breaks in chapters without scene headings, writes a repaired copy and a project for **Restore project (.json)** with one frame per scene. Open **Story → Scene index** to jump to a scene. Add reusable images in **Assets**. In **Scenes → Editor**, bind images in order, write the matching @image tags and describe each visible expression. Save a draft or attach an image with it. A failed save leaves your edits visible for retry. Swipe across the scene to move between frames or use Previous and Next. Open **More → History** to compare two takes, choose a master and record approvals separately.

**Plan a storyboard.** After reviewing story records, open **Scenes → Storyboard → Plan illustrations**. Choose the current chapter, selected chapters, a passage range or the whole manuscript, and Sparse, Balanced, Detailed or Custom density. Custom takes a target count and optional per-chapter limits. Tap **Preview plan**. Each row shows the frame ID, source excerpt, shot purpose, protection and reference readiness. Expand a row for the surrounding prose with its ▲ marker, cast, expressions, gaze, wardrobe, inputs in order and the reason for selection. Pin, exclude, split, combine or move proposals, edit a shot brief, or include an omitted moment. **Add a frame by hand** takes a passage and an exact quote. **Preview in Reader** shows temporary markers without changing the saved Reader. **Apply selected changes** writes the ticked rows together and shows the first missing reference. Pinned frames, edited prompts, takes, approvals, held slots and notes are kept. Use **Undo** to restore the previous plan and **Restore** for a retired frame. Planning works offline and sends nothing. **Suggest beats** is the exception: it runs structured analysis on the selected passages with your instruction, using the text profile, and needs the local server. Review and commit its draft in Story, then preview again.

To revise a manual frame later, reopen **Plan illustrations**, expand the frame and choose **Save brief** or **Unpin**. Apply the selected changes. Unpinning keeps the frame in place. A later plan can propose retiring an unprotected frame.

**Reading and appearance.** Reader hides empty frames and editing controls. Return to Scenes for production work. Choose Auto, Light or Dark in the header. The browser remembers your choice.

**Back up.** More → Export project saves one private JSON. On Android, save it through the system file picker to your private Drive or device. In the Library, **Restore project (.json)** opens a Studio backup or a frame list as a separate copy. To restore a disk revision, select its project.json together with the files in its media folder. Studio imports nothing if an image is missing or damaged. Images that only link to Drive need no file. **More → Settings → Disk storage** shows what the server keeps for a disk project and removes unused images after you confirm the list. Keep using the same browser and address. Browser data can be cleared. Export before moving devices or switching origins.

**Connect an assistant.** Give it [AGENTS.md](AGENTS.md) and access to a separate private project folder or a Studio export. Specify review, planning, import or generation and the intended frames. It can read the full project instead of asking for individual prompts. For manual work, Scenes → Editor → Copy prompt works on localhost or HTTPS.

**Continue an existing production checkout.** Follow [the bridge guide](TOOLS.md). Use a verified snapshot and retain its original files. This application never changes your live worksheet automatically.
