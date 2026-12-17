"""Synthetic fixtures only. Run: python -m unittest discover -s <this folder>."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import preprocess as pp  # noqa: E402

ROOT = Path(__file__).resolve().parents[4]
WEB = ROOT / "web"

COLLAPSING = (
    "\ufeff# The Lantern\r\n\r\n"
    "Chapter 1\r\n\r\n"
    "###Arrival\r\n\r\nThe ferry docked.\r\n\r\nShe stepped off.\r\n\r\n"
    "#\u00a0The Inn\r\n\r\nWarm light.\r\n\r\n"
    "    ### Upstairs\r\n\r\nA door creaks.\r\n\r\n"
    "\\#\\#\\# Night\r\n\r\nRain.\r\n\r\n"
    "The Harbor\r\n----------\r\n\r\nBoats.\r\n"
)


def codes(manifest):
    return [(f["line"], f["code"]) for f in manifest["findings"]]


class Detects(unittest.TestCase):
    def test_collapsing_manuscript_is_repaired_in_place(self):
        m, project, fixed = pp.build(COLLAPSING, "story.md")
        self.assertEqual(m["counts"]["studio_heading_mode_before"], 1)
        for line, code in [(5, "heading-no-space"), (11, "heading-odd-space"), (15, "heading-indented"),
                           (19, "heading-escaped"), (23, "heading-setext"), (3, "chapter-label")]:
            self.assertIn((line, code), codes(m))
        self.assertEqual(len(pp.lines_of(fixed)), len(pp.lines_of(COLLAPSING)))
        self.assertTrue(fixed.startswith("\ufeff# The Lantern\r\n"))
        self.assertIn("\r\n### Arrival\r\n", fixed)
        self.assertIn("\r\n# The Inn\r\n", fixed)
        self.assertIn("\r\n### Upstairs\r\n", fixed)
        self.assertIn("\r\n### Night\r\n", fixed)
        self.assertIn("\r\n## The Harbor\r\n\r\n\r\nBoats.", fixed)
        self.assertEqual([f["title"] for f in project["frames"]], ["The Lantern", "Arrival", "The Inn", "Upstairs", "Night", "The Harbor"])
        self.assertEqual(project["frames"][1]["source_lines"], [7, 9])
        self.assertEqual(project["manuscript"], fixed)

    def test_untouched_when_clean(self):
        text = "# Book\n\n## One\n\nA.\n\n## Two\n\nB.\n"
        m, project, fixed = pp.build(text, "clean.md")
        self.assertEqual(fixed, text)
        self.assertFalse(m["repaired"])
        self.assertEqual(m["scene_level"], 2)
        self.assertEqual([s["title"] for s in m["scenes"]], ["One", "Two"])
        self.assertEqual(m["counts"]["chapters"], 1)
        self.assertEqual([x for x in m["findings"] if x["severity"] != "info"], [])

    def test_promotions(self):
        text = "# Chapter One\n\nOpening.\n\n***\n\nMiddle.\n\n**The Cliff**\n\nWind.\n\nScene 4\n\nEnd.\n"
        m, project, fixed = pp.build(text, "x.md", promote={"breaks", "bold", "labels"})
        self.assertEqual(m["scene_level"], 2)
        self.assertEqual(fixed.split("\n")[4], "## Scene 2")
        self.assertIn("\n## The Cliff\n", fixed)
        self.assertIn("\n## Scene 4\n", fixed)
        self.assertEqual([f["title"] for f in project["frames"]], ["Chapter One", "Scene 2", "The Cliff", "Scene 4"])
        plain, _, kept = pp.build(text, "x.md")
        self.assertEqual(kept, text)
        self.assertEqual(len(plain["scenes"]), 1)

    def test_empty_and_skipped(self):
        m, _, _ = pp.build("# A\n\n### B\n\n### C\n\nText.\n", "x.md")
        self.assertIn((3, "skipped-level"), codes(m))
        self.assertIn((3, "empty-scene"), codes(m))
        m, _, _ = pp.build("Just prose.\n\nMore.\n", "x.md")
        self.assertIn((1, "no-headings"), codes(m))

    def test_fenced_and_hashtag_lines(self):
        text = "# A\n\n```\n#notaheading\n```\n\n#hashtag and #more in prose\n"
        m, _, fixed = pp.build(text, "x.md")
        self.assertEqual(fixed, text)
        self.assertNotIn("heading-no-space", [c for _, c in codes(m)])

    def test_repairs_and_splits_leave_fenced_lines_unchanged(self):
        for marker in ("~", chr(96)):
            with self.subTest(marker=marker):
                fence = marker * 4
                block = f"{fence}md\n\nExample.\n\n{fence} text\n\n##Title\n\n## Title ##\n\nBody.\n\n{fence}{marker}"
                text = "# A\n\n" + block + "\n\n##Outside\n\nEnd."
                m, project, fixed = pp.build(text, "x.md", split="balanced", split_at=[9])
                self.assertEqual(fixed, text.replace("##Outside", "## Outside"))
                self.assertEqual(project["manuscript"], fixed)
                self.assertIn((11, "heading-in-code-fence"), codes(m))
                self.assertNotIn((11, "closing-hashes"), codes(m))
                self.assertNotIn((9, "auto-scene"), codes(m))

    def test_studio_heading_regex_has_not_drifted(self):
        source = (WEB / "studio.js").read_text()
        self.assertIn(r"const heading=/^\uFEFF? {0,3}#{1,6}[ \t]+(.+?)\s*$/", source)
        self.assertIn("if(mode!=='line'&&match){title=match[1];group=null;return}", source)
        self.assertIn("title:(title||line.trim()).slice(0,48)", source)

    @unittest.skipUnless(shutil.which("node"), "node is required for the Studio outline check")
    def test_project_restores_with_matching_outline(self):
        _, project, _ = pp.build(COLLAPSING, "story.md", promote={"labels"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            path.write_text(json.dumps(project))
            script = (
                "import {structure} from %s\n"
                "import {readFileSync} from 'node:fs'\n"
                "const q=JSON.parse(readFileSync(process.argv[1],'utf8'))\n"
                "const s=await structure(q.manuscript,q.structure)\n"
                "const line=id=>s.passages.find(p=>p.id===id).first\n"
                "console.log(JSON.stringify({chapters:s.chapters.map(c=>line(c.first)),scenes:s.scenes.map(c=>line(c.first)),overrides:s.overrides}))\n"
            ) % json.dumps((WEB / "manuscript.js").as_uri())
            out = subprocess.run(["node", "--input-type=module", "-e", script, str(path)], check=True, capture_output=True, text=True).stdout
        result = json.loads(out)
        self.assertEqual(result["overrides"], project["structure"]["overrides"])
        # Chapters at the title, Chapter 1, The Inn and The Harbor. Scenes open at
        # each chapter plus every ### scene heading after prose.
        self.assertEqual(result["chapters"], [1, 3, 11, 23])
        self.assertEqual(result["scenes"], [1, 3, 11, 15, 19, 23])


FILLER = "The lamps swayed and the gulls argued over scraps near the pilings below the old harbor wall. " * 6
STORY = "\n\n".join([
    "# Chapter One",
    "Mara Quill stepped off the ferry. Mara looked for Tobin. " + FILLER,
    "“You came,” Tobin said to Mara.",
    "“Where else?” Mara asked Tobin.",
    "Meanwhile, across the bay, Reyes studied the charts with Halloran. " + FILLER,
    "Halloran poured the rum and Reyes drank. " + FILLER,
    "***",
    "Mara walked the cliff path with Tobin. " + FILLER,
    "Tobin pointed at the lighthouse for Mara. " + FILLER,
    "Later, Tobin said, “Look.”",
    "“I see it,” Mara said.",
]) + "\n"


class ReviewFixes(unittest.TestCase):
    def test_short_fence_does_not_close_longer_one(self):
        text = "# A\n\n````\n```\n##Inside\n````\n\nProse.\n"
        m, _, fixed = pp.build(text, "x.md")
        self.assertEqual(fixed, text)
        self.assertNotIn("heading-no-space", [c for _, c in codes(m)])

    def test_title_cut_inside_emoji_stays_writable(self):
        text = "# " + "a" * 47 + "\U0001F30A tide\n\nProse.\n"
        m, project, _ = pp.build(text, "x.md")
        self.assertEqual(len(project["frames"][0]["title"].encode("utf-16-le", "surrogatepass")), 96)
        pp.report(m).encode("utf-8")
        pp.worksheet(m).encode("utf-8")
        json.dumps(m, ensure_ascii=True).encode("utf-8")

    def test_promoted_chapters_stay_chapters(self):
        m, project, _ = pp.build("Chapter 1\n\nA.\n\nChapter 2\n\nB.\n", "x.md", promote={"labels"})
        self.assertEqual(m["scene_level"], 2)
        self.assertEqual(m["counts"]["chapters"], 2)
        self.assertEqual(project["structure"]["overrides"], {})

    def test_bom_only_line_is_blank_like_studio(self):
        text = "\ufeff\n# A\n\nProse.\n"
        m, project, _ = pp.build(text, "x.md")
        self.assertEqual([f["title"] for f in project["frames"]], ["A"])
        self.assertEqual(m["counts"]["studio_paragraph_mode"], 1)


class Splits(unittest.TestCase):
    def test_cues_breaks_and_conversations(self):
        m, project, fixed = pp.build(STORY, "s.md", split="detailed")
        self.assertEqual(len(pp.lines_of(fixed)), len(pp.lines_of(STORY)))
        auto = [h for h in m["outline"] if h.get("repair") == "auto-split"]
        self.assertEqual([h["title"] for h in auto], ["Meanwhile, across the bay, Reyes…", "Mara walked the cliff path with Tobin"])
        self.assertEqual(m["scene_level"], 2)
        self.assertTrue(all(fixed.split("\n")[h["line"] - 1].startswith("## ") for h in auto))
        self.assertIn("scene break marker", auto[1]["reasons"])
        self.assertIn("cast changes to Halloran, Reyes", auto[0]["reasons"])
        # No split inside the closing exchange, and none inside the opening one.
        self.assertEqual(len(project["frames"]), 3)
        self.assertNotIn("scene-break", [c for _, c in codes(m)])
        self.assertEqual(pp.build(STORY, "s.md")[2], STORY)

    def test_manual_overrides(self):
        lines = pp.lines_of(STORY)
        meanwhile = next(i + 1 for i, t in enumerate(lines) if t.startswith("Meanwhile"))
        later = next(i + 1 for i, t in enumerate(lines) if t.startswith("Later"))
        m, project, _ = pp.build(STORY, "s.md", split="detailed", split_at=[later], keep_together=[meanwhile])
        titles = [h["title"] for h in m["outline"] if h.get("repair") == "auto-split"]
        self.assertEqual(titles, ["Mara walked the cliff path with Tobin", "Later, Tobin said, “Look"])

    def test_long_scene_is_divided(self):
        text = "# One\n\n" + "\n\n".join("Paragraph %d. %s" % (i, FILLER) for i in range(30)) + "\n"
        m, _, fixed = pp.build(text, "x.md", split="balanced")
        self.assertTrue(all(s["words"] <= 2500 for s in m["scenes"]), [s["words"] for s in m["scenes"]])
        self.assertGreater(len(m["scenes"]), 1)
        self.assertEqual(len(pp.lines_of(fixed)), len(pp.lines_of(text)))

    @unittest.skipUnless(shutil.which("node"), "node is required for the Studio outline check")
    def test_split_project_outline(self):
        _, project, _ = pp.build(STORY, "s.md", split="detailed")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            path.write_text(json.dumps(project))
            script = (
                "import {structure} from %s\n"
                "import {readFileSync} from 'node:fs'\n"
                "const q=JSON.parse(readFileSync(process.argv[1],'utf8'))\n"
                "const s=await structure(q.manuscript,q.structure)\n"
                "console.log(JSON.stringify([s.chapters.length,s.scenes.length]))\n"
            ) % json.dumps((WEB / "manuscript.js").as_uri())
            out = subprocess.run(["node", "--input-type=module", "-e", script, str(path)], check=True, capture_output=True, text=True).stdout
        # The *** line is also a divider in Studio's outline, next to the new heading.
        self.assertEqual(json.loads(out)[0], 1)
        self.assertGreaterEqual(json.loads(out)[1], 3)


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(Path(pp.__file__)), *args], capture_output=True, text=True)

    def test_outputs_and_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            src = t / "story.md"
            src.write_bytes(COLLAPSING.encode())
            r = self.run_cli(str(src), "--manifest", str(t / "m.json"), "--worksheet", str(t / "w.md"),
                             "--fixed", str(t / "f.md"), "--project", str(t / "p.json"), "--report", str(t / "r.md"))
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertEqual(src.read_bytes(), COLLAPSING.encode())
            self.assertEqual(json.loads((t / "m.json").read_text())["format"], "vns-scenes/1")
            self.assertIn("## S002 · Arrival", (t / "w.md").read_text())
            self.assertEqual(json.loads((t / "p.json").read_text())["format"], "vns/1")
            self.assertIn("heading import makes 1 scene", (t / "r.md").read_text())
            again = self.run_cli(str(src), "--report", str(t / "r.md"))
            self.assertEqual(again.returncode, 2)
            self.assertEqual(self.run_cli(str(src), "--fixed", str(src)).returncode, 2)
            self.assertEqual(self.run_cli(str(src), "--fixed", str(ROOT / "leak.md")).returncode, 2)
            self.assertFalse((ROOT / "leak.md").exists())
            clean = t / "fixed-run"
            self.assertEqual(self.run_cli(str(t / "f.md"), "--promote", "labels", "--fixed", str(clean)).returncode, 0)
            self.assertEqual(self.run_cli(str(src), "--split-at", "5").returncode, 2)
            r = self.run_cli(str(src), "--split", "detailed", "--split-at", "x")
            self.assertEqual(r.returncode, 2)
            link = t / "link.md"
            os.link(src, link)
            self.assertEqual(self.run_cli(str(src), "--fixed", str(link), "--force").returncode, 2)
            self.assertEqual(src.read_bytes(), COLLAPSING.encode())
            other = t / "other.md"
            other.write_text("keep")
            os.link(other, t / "out.md")
            self.assertEqual(self.run_cli(str(src), "--fixed", str(t / "out.md"), "--force").returncode, 1)
            self.assertEqual(other.read_text(), "keep")
            (t / "afile").write_text("x")
            r = self.run_cli(str(src), "--report", str(t / "afile" / "r.md"))
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertNotIn("Traceback", r.stderr)
            (t / "bom.md").write_text("\ufeff \n")
            self.assertEqual(self.run_cli(str(t / "bom.md")).returncode, 2)
            (t / "bad.md").write_bytes(b"\xff")
            self.assertEqual(self.run_cli(str(t / "bad.md")).returncode, 2)


if __name__ == "__main__":
    unittest.main()
