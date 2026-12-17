# Start here

**For disk projects on Android**, follow the [Debian PRoot server setup](README.md#local-server-with-disk-projects). Open the terminal link, then use More → Settings → Save to disk. Edits remain in your browser until you save a revision.

## Connect providers on Android

1. Start the [local server](README.md#local-server-with-disk-projects) in Debian PRoot and open the printed link. Choose **Provider settings** in Library. Inside a project, use **More → Settings → Provider settings**.
2. In **Connections**, select ChatGPT, Claude or Grok CLI. Sign in with the indicated command in the same Debian environment and user account that runs Studio. Choose **Test connection**. For an API provider, enter the key or use an environment variable, save, then test.
3. In **Text**, choose providers and models separately for analysis and prompt writing. In **Images**, set reference and scene profiles, resolution and framing. For each task, select a provider, tap **Load models**, then pick a **Model** or type a **Model ID**. Use **Jobs** for concurrency and status-check retries. Tap **Save settings**. These preferences apply across projects.
4. Connection checks do not generate content. Back up the [encryption key](TOOLS.md#protecting-settings) separately.

## Analyze a complete manuscript

1. Check **Story → Manuscript → Manuscript outline** and correct chapter breaks before starting. Select the analysis provider under **More → Settings → Provider settings → Text**.
2. Open **Story → Analysis → Structured analysis**. Choose Quick for highlights, Standard for regular coverage, Detailed for minor details or Custom for your instructions. Strict and Manual leave unverified details out. Assisted permits labeled inferences. Automatic asks for proposed visual details. These remain draft records.
3. Under **Analysis settings**, choose categories and set the model context to the window supported by your model. Leave room for instructions and the output limit configured in Text. Tap **Start structured analysis** once. If another tab changed provider settings, Studio refreshes the provider, model and output reserve while retaining your notes and analysis options. Check the new settings and tap Start again. The selected provider receives the story in segments. There may be multiple billable calls.
4. Keep the local server running. Return to the same browser project and open **Story → Analysis** to check progress. **Pause analysis** and **Cancel analysis** take effect between requests. Resume a paused run. After an interruption check provider activity before tapping **Retry unfinished segment**. If settings changed, cancel and start again with the current profile.
5. Tap **Save production draft** before starting another run or moving devices. This replaces the project's previous machine draft. **Review analysis draft** lists new records and added, changed and removed facts. Tap **Apply to production records** to commit them. If another tab changed the records after the preview, Studio refuses and shows the new preview. Production notes, illustration prompts and approved images remain separate.

Save a disk revision or export the project to carry the records with you. The browser can review, edit and reopen saved records offline. An outline change makes an unapplied draft stale. Structured analysis does not generate illustrations.

## Review production records

1. **Story → Overview** counts records, open issues, stale citations and changed passages. Tap a count to open the matching list. **Recent changes** shows the latest commits. **Undo** reverses the last record change, including a merge.
2. **Assets → Characters**, **Locations**, **Wardrobes** and **Objects** list records. **Show** filters by status. Tick records and use **Approve**, **Reject**, **Remove**, **Restore**, **Lock** or **Merge selected**. Open **Review** on a record to rename it, change or add a value, lock single fields, set the reference priority and link a master from Reference images. Tap **Save record**. A manual value wins over cited evidence. **Open in text** shows the exact quote highlighted in Story → Manuscript. Tick evidence and tap **Split selected evidence** to separate a namesake.
3. **Story → Issues** lists conflicts. **Accept as change** treats the later value as a transition. **Keep earlier state** and **Dismiss** close the issue. **Reopen** brings it back. **Story → Timeline** shows ongoing traits and ownership through any passage in a chosen timeline, plus events, beats and anchors.
4. To revise the story, open **Story → Manuscript → Edit manuscript**, change the text and tap **Save manuscript revision**. Unchanged passages keep their citations. Citations in changed passages become stale and their records are marked for rechecking. Illustration anchors after the edit move with the text. Anchors inside it appear in Diagnostics until you check and save that scene. A revision cannot be undone from Overview.
5. With the server running, **Story → Chapters** reanalyzes the ticked chapters or just the changed passages, for all categories or one group. **Regenerate from citations** in a record reruns that record's passages. Each run is a new draft: review and apply it. Locked records and fields, manual values, approvals, masters and takes stay as they are.
6. **Assets → Reference images** ranks reference needs from essential to low. One-off mentions are skipped unless you set a priority. Characters need a facial master in @image1, head and bare shoulders, and a knees-up build. Expressions and gaze come from each frame's text. **Story → Overview → Export hand-off** downloads `handoff.vns.json` for Phase 4 frame planning. It lists approved and draft records, continuity, beats, anchors, frames and reference needs, and never starts a render.

## Generate from your phone

- **Story → Analysis → Analyze manuscript** sends the manuscript to the selected text profile. Edit the notes and tap **Save analysis**. Production notes stay editable without the server; they are saved with the project and its exports.
- **Assets → Generate reference** uses the reference name, prompt and framing. The default SpicyAPI reference model takes text only, so a reference prompt must not contain @image tags.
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

**Check the outline.** After planning, open **Story → Manuscript → Manuscript outline**. Older browser projects can use **Build manuscript outline**. Choose a passage to see its text and source lines. Use **Start here** and **Save boundary** to start a chapter or narrative scene, continue the previous section or restore automatic detection. The first passage always starts a chapter. These changes leave illustration frames and production notes alone. The token count is a rough estimate. No provider runs during import or outline editing.

**Plan illustrations.** Check the title and scene count before tapping **Plan scenes**. The default groups wrapped lines into paragraphs separated by blank lines. Choose Markdown heading to group paragraphs under each # heading, or Nonempty line for one frame per line. Paragraph and heading modes use headings as scene titles and keep them in the manuscript. Open **Story → Scene index** to jump to a scene. Add reusable images in **Assets**. In **Scenes → Editor**, bind images in order, write the matching @image tags and describe each visible expression. Save a draft or attach an image with it. A failed save leaves your edits visible for retry. Swipe across the scene to move between frames or use Previous and Next. Open **More → History** to compare two takes, choose a master and record approvals separately.

**Reading and appearance.** Reader hides empty frames and editing controls. Return to Scenes for production work. Choose Auto, Light or Dark in the header. The browser remembers your choice.

**Back up.** More → Export project saves one private JSON. On Android, save it through the system file picker to your private Drive or device. In the Library, **Restore project (.json)** opens a Studio backup or a frame list as a separate copy. Keep using the same browser and address. Browser data can be cleared. Export before moving devices or switching origins.

**Connect an assistant.** Give it [AGENTS.md](AGENTS.md) and access to a separate private project folder or a Studio export. Specify review, planning, import or generation and the intended frames. It can read the full project instead of asking for individual prompts. For manual work, Scenes → Editor → Copy prompt works on localhost or HTTPS.

**Continue an existing production checkout.** Follow [the bridge guide](TOOLS.md). Use a verified snapshot and retain its original files. This application never changes your live worksheet automatically.
