"""Phase 4. Build the browser-safe storyboard rules resource from the trusted bundled skill.

python studio_skill.py            writes web/illustrator-rules.json
python studio_skill.py --check    fails when the resource has drifted from SKILL.md

The resource carries text only. It holds no scripts and is never built from a project's files.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILL = ROOT / ".agents/skills/visual-novel-illustrator/SKILL.md"
TARGET = ROOT / "web/illustrator-rules.json"
FORMAT = "vns-rules/1"

# Resource key -> heading in SKILL.md. Every entry is required.
SECTIONS = {
    "beat_selection": "## 3. Illustrate after approval",
    "binding_order": "## Mandatory reference tagging",
    "expressions": "### Facial expressions in every scene",
    "manifest": "## 4. Scene manifest and portable handoff",
    "lean_prompts": "## Keep prompts lean",
}
TEMPLATES = {
    "illustration": "### Illustration after approval",
    "multi_character": "### Multi-character illustration",
    "continuity": "### Continuity-dependent illustration",
    "location": "### Location or reverse view",
    "prop": "### Prop",
}


def section(text, heading):
    lines = text.split("\n")
    try:
        start = lines.index(heading)
    except ValueError:
        raise SystemExit("SKILL.md has no section " + heading) from None
    level = len(heading) - len(heading.lstrip("#"))
    body = []
    fenced = False
    for line in lines[start + 1:]:
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and re.match(r"#{1,%d} " % level, line):
            break
        body.append(line)
    return "\n".join(body).strip()


def template(text, heading):
    body = section(text, heading)
    match = re.search(r"```text\n(.*?)\n```", body, re.S)
    if not match:
        raise SystemExit("SKILL.md template has no text block: " + heading)
    notes = (body[:match.start()] + body[match.end():]).strip()
    return {"heading": heading.lstrip("# "), "text": match.group(1), "notes": notes}


def build():
    raw = SKILL.read_bytes()
    text = raw.decode("utf-8").replace("\r\n", "\n")
    version = re.search(r"^# Visual Novel Illustrator v(\d+\.\d+\.\d+)$", text, re.M)
    if not version:
        raise SystemExit("SKILL.md has no version heading")
    content = {
        "sections": {key: section(text, heading) for key, heading in SECTIONS.items()},
        "templates": {key: template(text, heading) for key, heading in TEMPLATES.items()},
    }
    digest = hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True,
                                       separators=(",", ":")).encode()).hexdigest()
    return {"format": FORMAT, "skill": "visual-novel-illustrator", "version": version.group(1),
            "source": SKILL.relative_to(ROOT).as_posix(), "source_sha256": hashlib.sha256(raw).hexdigest(),
            "digest": digest, "required": {"sections": list(SECTIONS), "templates": list(TEMPLATES)}, **content}


def serialize(data):
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="compare web/illustrator-rules.json with SKILL.md")
    args = parser.parse_args()
    expected = serialize(build())
    if args.check:
        current = TARGET.read_text(encoding="utf-8") if TARGET.is_file() else ""
        if current != expected:
            sys.exit("web/illustrator-rules.json has drifted from SKILL.md. Run python studio_skill.py and commit the result.")
        print("PASS storyboard rules match SKILL.md", json.loads(expected)["version"])
        return
    TARGET.write_text(expected, encoding="utf-8")
    print("Wrote", TARGET.relative_to(ROOT))


if __name__ == "__main__":
    main()
