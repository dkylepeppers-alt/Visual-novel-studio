# Start here

**Try it on Android.** In Termux, install Python and Git, then launch the local app.

```sh
pkg install python git
git clone https://github.com/dkylepeppers-alt/Visual-novel-studio.git
cd Visual-novel-studio
python -m http.server 8080 --bind 127.0.0.1 --directory web
```

Open [Studio on this phone](http://127.0.0.1:8080/) in Chrome. Tap **Try demo** and switch between Reader and Storyboard. The first scene has a reference and an empty frame. The second has a selected take. Check the last scene in Diagnostics. Use Chrome’s install or home screen option after the first load.

**Create your own.** Library → New story accepts pasted text and plain UTF-8 files. Each nonempty line starts a scene. Add reusable images in References. In Scenes, bind images in order, write the matching @image tags and describe each visible expression. Save a draft or attach an image with it. A failed save leaves your edits visible for retry. Choose alternate images and record approvals separately in History.

**Back up.** Settings → Export project saves one private JSON. On Android, save it through the system file picker to your private Drive or device. Import JSON creates a separate copy. Keep using the same browser and address. Browser data can be cleared. Export before moving devices or switching origins.

**Connect an assistant.** Give it [AGENTS.md](AGENTS.md) and access to a separate private project folder or a Studio export. Specify review, planning, import or generation and the intended frames. It can read the full project instead of asking for individual prompts. For manual work, Scenes → Copy prompt works on localhost or HTTPS.

**Continue an existing production checkout.** Follow [the bridge guide](TOOLS.md). Use a verified snapshot and retain its original files. This application never changes your live worksheet automatically.
