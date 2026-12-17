#!/usr/bin/env python3
"""Pre-process a Markdown manuscript into scenes for Visual Novel Studio.

Reads one UTF-8 manuscript, never changes it, and reports how Studio will split
it. Studio's "Markdown heading" import starts a scene only at a line shaped
exactly like `# Title` (up to three leading spaces, one to six `#`, then a space
or tab). Headings in any other form are silently treated as prose, so the whole
story collapses into one scene, while the paragraph mode makes one scene per
paragraph. This tool finds the near-miss headings, can write a repaired copy
with the same line numbers, and emits a scene manifest, an agent worksheet and a
vns/1 project that Studio's Restore project opens with the same frames and
outline that its own heading import would make.

Standard library only. Exit status: 0 clean, 1 findings at --fail-on level,
2 unusable input or refused output.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

FORMAT = "vns-scenes/1"
STUDIO_TITLE_UNITS = 48
# Studio's frame splitter (web/studio.js `heading`). Lines are LF-split.
STUDIO_HEADING = re.compile(r"^\ufeff? {0,3}(#{1,6})[ \t]+(.+?)\s*$")
# Studio's outline (web/manuscript.js `blocks`) tests the trimmed line.
OUTLINE_HEADING = re.compile(r"^#{1,6}[ \t]+(.+)")
OUTLINE_CHAPTER = re.compile(
    r"^(?:chapter|part|book)\s+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)\b"
    r"(?:\s*[:.\-–—].*)?$|^(?:prologue|epilogue)$", re.I)
OUTLINE_BREAK = re.compile(r"^(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$")
JS_SPACE = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"

# Near misses. Each yields (level, title) and is fixable in place.
NO_SPACE = re.compile(r"^\ufeff?[ \t]*(#{1,6})([^\s#].*?)\s*$")
ODD_SPACE = re.compile(r"^\ufeff?[ \t]*(#{1,6})[\u00a0\u2000-\u200b\u202f\u3000\ufeff]+(.+?)\s*$")
INDENTED = re.compile(r"^\ufeff?(?: {4,}|[ ]{0,3}\t[ \t]*)(#{1,6})[ \t]+(.+?)\s*$")
ESCAPED = re.compile(r"^\ufeff?[ \t]*(\\#(?:\\?#){0,5})[ \t\u00a0]+(.+?)\s*$")
CLOSING = re.compile(r"^(.*?\S)[ \t]+#+$")
SETEXT = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
BOLD_LINE = re.compile(r"^\ufeff?[ \t]*(\*\*|__)(?!\s)([^*_]{1,80}?)(?<!\s)\1[ \t]*$")
SCENE_LABEL = re.compile(r"^(?:scene|section)\s+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)\b(?:\s*[:.\-–—].*)?$", re.I)
WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")


class Refused(Exception):
    pass


def js_trim(s: str) -> str:
    return s.strip(JS_SPACE)


def studio_title(s: str) -> str:
    """Slice like JavaScript's String.slice(0, 48), which counts UTF-16 units."""
    units = s.encode("utf-16-le", "surrogatepass")
    return units[: STUDIO_TITLE_UNITS * 2].decode("utf-16-le", "surrogatepass")


def lines_of(text: str) -> list[str]:
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def newline_style(text: str) -> str:
    crlf = text.count("\r\n")
    cr = text.count("\r") - crlf
    lf = text.count("\n") - crlf
    kinds = [k for k, n in (("CRLF", crlf), ("CR", cr), ("LF", lf)) if n]
    return kinds[0] if len(kinds) == 1 else ("none" if not kinds else "mixed")


def clean_title(title: str) -> str:
    m = CLOSING.match(title)
    return m.group(1) if m else title


# ---------------------------------------------------------------- analysis
def fenced_lines(lines: list[str]) -> set[int]:
    """One-based lines protected from both heading repairs and scene insertions."""
    protected = set()
    fence = None
    for n, raw in enumerate(lines, 1):
        if n == 1:
            raw = raw.removeprefix("\ufeff")
        match = FENCE.match(raw)
        if fence is not None:
            protected.add(n)
            if match and match[1].startswith(fence) and not raw[match.end():].strip(" \t"):
                fence = None
        elif match:
            fence = match[1]
            protected.add(n)
    return protected


def scan(lines: list[str], promote: set[str]) -> tuple[list[dict], list[dict]]:
    """Return recognized headings and findings for LF-split lines."""
    headings, findings = [], []
    protected = fenced_lines(lines)

    def find(severity, code, line, message, fix=None):
        findings.append({"severity": severity, "code": code, "line": line, "message": message, **({"fix": fix} if fix else {})})

    for i, raw in enumerate(lines):
        n = i + 1
        m = STUDIO_HEADING.match(raw)
        if m:
            level, title = len(m.group(1)), m.group(2)
            display = title if n in protected else clean_title(title)
            headings.append({"line": n, "level": level, "title": display, "raw_title": title})
            if n in protected:
                find("warning", "heading-in-code-fence", n, "Heading inside a fenced block. Studio still splits a scene here.")
            elif CLOSING.match(title):
                find("info", "closing-hashes", n, "Closing # marks become part of Studio's scene title.", "# " + clean_title(title))
            if len(title.encode("utf-16-le")) > STUDIO_TITLE_UNITS * 2:
                find("info", "long-title", n, f"Studio shortens frame titles to {STUDIO_TITLE_UNITS} characters.")
            continue
        value = js_trim(raw)
        if not value or n in protected:
            continue
        # Near misses: Studio's heading import treats these lines as prose.
        for code, pattern, why in (
            ("heading-odd-space", ODD_SPACE, "A non-breaking or invisible space follows #"),
            ("heading-no-space", NO_SPACE, "No space after #"),
            ("heading-indented", INDENTED, "Indented four spaces or a tab"),
            ("heading-escaped", ESCAPED, "Escaped \\# from a word processor export"),
        ):
            mm = pattern.match(raw)
            if mm and not (code == "heading-no-space" and not looks_like_heading(lines, i)):
                level = mm.group(1).count("#")
                title = clean_title(mm.group(2).strip(JS_SPACE))
                find("error", code, n, f"{why}. Studio does not see this heading, so the scene merges into the previous one.", "#" * level + " " + title)
                headings.append({"line": n, "level": level, "title": title, "raw_title": title, "repair": code})
                break
        else:
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            prev = lines[i - 1] if i else ""
            sm = SETEXT.match(nxt)
            if sm and not js_trim(prev) and not OUTLINE_BREAK.match(value):
                level = 1 if sm.group(1)[0] == "=" else 2
                find("error", "heading-setext", n, "Underlined heading. Studio does not see it.", "#" * level + " " + value)
                headings.append({"line": n, "level": level, "title": value, "raw_title": value, "repair": "heading-setext"})
                continue
            isolated = not js_trim(prev) and not js_trim(nxt)
            bm = BOLD_LINE.match(raw)
            if bm and isolated:
                title = bm.group(2).strip()
                find("warning", "bold-line", n, "A bold line on its own looks like a scene title but is prose to Studio.", "promote with --promote bold")
                if "bold" in promote:
                    headings.append({"line": n, "level": None, "title": title, "raw_title": title, "repair": "bold-line", "kind": "scene"})
                continue
            plain = value.strip("*_ ")
            if OUTLINE_CHAPTER.match(plain) and isolated:
                find("warning", "chapter-label", n, "Plain chapter label. Studio's outline starts a chapter here, the heading import does not.", "promote with --promote labels")
                if "labels" in promote:
                    headings.append({"line": n, "level": None, "title": plain, "raw_title": plain, "repair": "chapter-label", "kind": "chapter"})
                continue
            if SCENE_LABEL.match(plain) and isolated:
                find("warning", "scene-label", n, "Plain scene label. Studio treats it as prose.", "promote with --promote labels")
                if "labels" in promote:
                    headings.append({"line": n, "level": None, "title": plain, "raw_title": plain, "repair": "scene-label", "kind": "scene"})
                continue
            if OUTLINE_BREAK.match(value) and not SETEXT_UNDER(lines, i):
                find("info", "scene-break", n, "Scene break marker. Studio's heading import keeps it inside the current scene.", "promote with --promote breaks")
                if "breaks" in promote:
                    headings.append({"line": n, "level": None, "title": None, "raw_title": value, "repair": "scene-break", "kind": "scene"})
            if re.match(r"^\ufeff? {0,3}#{7,}\s", raw):
                find("warning", "heading-too-deep", n, "Seven or more # marks are not a heading.")
    return headings, findings


def SETEXT_UNDER(lines, i):
    return i > 0 and bool(js_trim(lines[i - 1])) and bool(SETEXT.match(lines[i]))


def looks_like_heading(lines, i):
    """#Word lines count as headings only when short and standing alone."""
    prev = lines[i - 1] if i else ""
    return len(js_trim(lines[i])) <= 80 and not js_trim(prev) and not re.search(r"\s#\w", lines[i])


def settle_levels(headings, scene_level, chapter_level, nest=False):
    """Give promoted lines a level and choose the scene level."""
    known = [h["level"] for h in headings if h["level"]]
    deepest = max(known) if known else None
    has_chapters = any(h.get("kind") == "chapter" for h in headings)
    has_scenes = nest or any(h.get("kind") == "scene" for h in headings)
    if scene_level is None:
        if has_scenes:
            # Promoted scene markers nest under the headings already present.
            scene_level = min(6, max(deepest or 0, chapter_level if has_chapters else 0) + 1)
        else:
            scene_level = deepest or 1
            if has_chapters and scene_level <= chapter_level:
                # Promoted chapters must stay chapters.
                scene_level = min(6, chapter_level + 1)
    counters = {}
    for h in headings:
        if h["level"] is None:
            h["level"] = chapter_level if h["kind"] == "chapter" else scene_level
    chapter = None
    for h in headings:
        if h["level"] < scene_level:
            chapter = h
            counters[id(h)] = 1
        if h.get("repair") == "scene-break":
            key = id(chapter) if chapter else None
            counters[key] = counters.get(key, 1) + 1
            h["title"] = f"Scene {counters[key]}"
    return scene_level


def repaired_text(text: str, headings) -> str:
    """Rewrite repaired heading lines in place, keeping every line number."""
    out, fixes = [], {h["line"]: h for h in headings if h.get("repair")}
    parts = re.split(r"(\r\n|\r|\n)", text)
    protected = fenced_lines(parts[::2])
    for idx in range(0, len(parts), 2):
        n = idx // 2 + 1
        line = parts[idx]
        h = fixes.get(n)
        if h:
            bom = "\ufeff" if line.startswith("\ufeff") else ""
            line = bom + "#" * h["level"] + " " + h["title"]
        elif n - 1 in fixes and fixes[n - 1]["repair"] == "heading-setext":
            line = ""
        elif n not in protected:
            m = STUDIO_HEADING.match(line)
            if m and CLOSING.match(m.group(2)):
                bom = "\ufeff" if line.startswith("\ufeff") else ""
                line = bom + m.group(1) + " " + clean_title(m.group(2))
        out.append(line)
        if idx + 1 < len(parts):
            out.append(parts[idx + 1])
    return "".join(out)


def studio_frames(lines):
    """Replicate Studio's 'Markdown heading' split (web/studio.js passages)."""
    groups, group, title = [], None, ""
    for i, line in enumerate(lines):
        m = STUDIO_HEADING.match(line)
        if m:
            title, group = m.group(2), None
            continue
        if not js_trim(line):
            continue
        if group is None:
            group = {"source_lines": [i + 1, i + 1], "title": studio_title(title or js_trim(line))}
            groups.append(group)
            title = ""
        group["source_lines"][1] = i + 1
    return groups


def paragraph_count(lines):
    count, inside = 0, False
    for line in lines:
        if STUDIO_HEADING.match(line):
            inside = False
            continue
        if not js_trim(line):
            inside = False
        elif not inside:
            count, inside = count + 1, True
    return count


def outline_overrides(lines, scene_level, first_file=True):
    """Passage IDs as Studio's outline assigns them, with boundary overrides.

    Headings shallower than the scene level stay chapters. Scene-level and
    deeper headings become narrative scenes in Studio's outline."""
    overrides, group, pid, body = {}, None, 0, False
    for i, raw in enumerate(lines):
        value = js_trim(raw)
        if not value:
            group = None
            continue
        hm = OUTLINE_HEADING.match(value)
        kind = "chapter" if hm or OUTLINE_CHAPTER.match(value) else "scene" if OUTLINE_BREAK.match(value) else "paragraph"
        if group is None or kind != "paragraph" or (first_file and pid == 0):
            pid += 1
            group = {"kind": kind}
            level = len(value) - len(value.lstrip("#")) if hm else 0
            if hm and pid > 1 and level >= scene_level:
                # A scene heading right under a chapter heading opens that
                # chapter's first scene instead of leaving a heading-only one.
                overrides["P%06d" % pid] = "scene" if body else "paragraph"
            body = kind == "paragraph"
        if kind != "paragraph":
            group = None
    return overrides


# ---------------------------------------------------------------- scene splitting
DENSITY = {  # threshold, minimum words, maximum words per scene
    "sparse": (4.0, 800, 5000),
    "balanced": (3.0, 400, 2500),
    "detailed": (2.0, 200, 1200),
}
STRONG_TIME = re.compile(
    r"^(?:the\s+(?:next|following)\s+(?:morning|day|evening|night|afternoon|week|month|year)"
    r"|(?:later|early|late)\s+(?:that|the\s+next)\s+\w+"
    r"|(?:hours|days|weeks|months|years|minutes)\s+later"
    r"|(?:an?|one|two|three|four|five|six|several|a\s+few)\s+(?:hours?|days?|weeks?|months?|years?)\s+(?:later|after|passed|went\s+by)"
    r"|that\s+(?:night|evening|afternoon|morning)|(?:the\s+)?morning\s+came|(?:at\s+)?(?:dawn|dusk|daybreak|sunrise|sunset|midnight)\b"
    r"|meanwhile|elsewhere|by\s+the\s+time|when\s+(?:she|he|they|i|we)\s+(?:woke|awoke|returned|arrived)"
    r"|(?:on\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b)", re.I)
SOFT_TIME = re.compile(r"^(?:later|afterward|afterwards|soon|eventually|the\s+rest\s+of\s+the|by\s+(?:morning|noon|evening|nightfall))\b", re.I)
PLACE = re.compile(
    r"^(?:back\s+(?:at|in|on|home)|across\s+(?:town|the\s+city|the\s+street)|on\s+the\s+other\s+side"
    r"|(?:at|in|inside|outside)\s+the\s+[a-z]+(?:\s+[a-z]+)?\s*[,.]|(?:outside|inside|upstairs|downstairs),)", re.I)
DIALOGUE = re.compile(r"[\"“”«»„「」]|^\s*[—–]\s*\S")
# Mid-sentence capitals identify names; any capitalized occurrence of a known
# name, sentence starts included, then counts toward a paragraph's cast.
NAME = re.compile(r"(?<![.!?]\s)(?<!^)\b([A-Z][a-z]{2,})\b")
ANY_NAME = re.compile(r"\b([A-Z][a-z]{2,})\b")
NOT_NAMES = {"The", "And", "But", "She", "Her", "His", "They", "Then", "When", "What", "This", "That", "There", "Mrs", "Miss",
             "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "God", "Sir", "Lord", "Lady"}


def paragraphs_in(lines, first, last):
    """Blank-line separated paragraphs in lines[first-1:last] as dicts."""
    out, cur = [], None
    for n in range(first, last + 1):
        text = lines[n - 1]
        if not js_trim(text):
            cur = None
            continue
        if cur is None:
            cur = {"start": n, "end": n, "text": []}
            out.append(cur)
        cur["end"] = n
        cur["text"].append(text)
    for para in out:
        body = " ".join(para.pop("text"))
        para["body"] = body.strip()
        para["words"] = len(WORD.findall(body))
        para["break"] = bool(OUTLINE_BREAK.match(js_trim(body)))
        para["dialogue"] = bool(DIALOGUE.search(body))
        para["names"] = {m for m in ANY_NAME.findall(body) if m not in NOT_NAMES}
    return out


def opener(body: str) -> str:
    return re.sub(r"^[\s\"“'‘(*_—–-]+", "", body)


def boundary_score(paras, i, known_names):
    """Score the gap before paras[i]. Higher means a likelier scene change."""
    para, prev = paras[i], paras[i - 1]
    head, score, why = opener(para["body"]), 0.0, []
    if prev["break"]:
        score += 5; why.append("scene break marker")
    if STRONG_TIME.match(head):
        score += 3; why.append("time jump: " + " ".join(head.split()[:4]))
    elif SOFT_TIME.match(head):
        score += 1.5; why.append("time cue: " + " ".join(head.split()[:3]))
    if PLACE.match(head):
        score += 2; why.append("place cue: " + " ".join(head.split()[:4]))
    before = set().union(*(p["names"] for p in paras[max(0, i - 3):i])) & known_names
    after = set().union(*(p["names"] for p in paras[i:i + 3])) & known_names
    if before and after:
        overlap = len(before & after) / len(before | after)
        if overlap == 0:
            score += 2; why.append("cast changes to " + ", ".join(sorted(after)[:3]))
        elif overlap < 0.34:
            score += 1; why.append("cast shifts")
    if prev["dialogue"] and para["dialogue"]:
        score -= 2; why.append("inside a conversation")
    return score, why


def scene_title(body: str) -> str:
    text = re.sub(r"[*_`#>]", "", opener(body))
    sentence = re.split(r"(?<=[.!?…])\s", text, maxsplit=1)[0].strip(" \"”'’")
    if len(sentence) <= 40:
        return sentence.rstrip(".,;:") or "Scene"
    cut = sentence[:40].rsplit(" ", 1)[0]
    return cut.rstrip(".,;:—–-") + "…"


def propose_splits(lines, level, density="balanced", force=(), refuse=()):
    """Propose scene headings inside sections that have none below `level`.

    Returns {blank_line_number: heading dict}. Each heading replaces the blank
    line just above the paragraph that opens the new scene, so no line number
    changes. Forced and refused lines name that paragraph's first line."""
    protected = fenced_lines(lines)
    threshold, low, high = DENSITY[density]
    force, refuse = set(force), set(refuse)
    counts, mid = {}, set()
    for text in lines:
        if STUDIO_HEADING.match(text):
            continue
        mid.update(NAME.findall(text))
        for name in ANY_NAME.findall(text):
            counts[name] = counts.get(name, 0) + 1
    known = {n for n, c in counts.items() if c >= 2 and n in mid and n not in NOT_NAMES}
    bounds = [i + 1 for i, t in enumerate(lines) if STUDIO_HEADING.match(t)]
    edges = [0] + bounds + [len(lines) + 1]
    found = {}
    for a, b in zip(edges, edges[1:]):
        paras = paragraphs_in(lines, a + 1, b - 1)
        if len(paras) < 2:
            continue
        scored = [(0.0, [])] + [boundary_score(paras, i, known) for i in range(1, len(paras))]
        words = [p["words"] for p in paras]
        cuts = {}
        since, total = words[0], sum(words)
        for i in range(1, len(paras)):
            start = paras[i]["start"]
            score, why = scored[i]
            if start in refuse or paras[i]["break"]:
                since += words[i]
                continue
            if start in force:
                cuts[i] = (99.0, ["requested"])
                since = 0
            elif paras[i - 1]["break"] or (score >= threshold and since >= (low // 4 if score >= threshold + 2 else low)
                                             and total - sum(words[:i]) >= low // 4):
                # An author's break marker always splits. A strong cue may
                # open a short scene; a weak one needs the minimum length.
                cuts[i] = (score, why)
                since = 0
            since += words[i]

        def fill(lo, hi):
            # Split any scene still over the maximum at its best gap.
            size = sum(words[lo:hi])
            if size <= high:
                return
            best = None
            for i in range(lo + 1, hi):
                left, right = sum(words[lo:i]), sum(words[i:hi])
                if paras[i]["start"] in refuse or paras[i]["break"] or min(left, right) < low // 2:
                    continue
                score, why = scored[i]
                key = (score, -abs(left - right))
                if best is None or key > best[0]:
                    best = (key, i, why)
            if best:
                cuts[best[1]] = (best[0][0], best[2] + [f"scene over {high} words"])
                fill(lo, best[1])
                fill(best[1], hi)

        marks = [0] + sorted(cuts) + [len(paras)]
        for lo, hi in zip(marks, marks[1:]):
            fill(lo, hi)
        for i, (score, why) in sorted(cuts.items()):
            para = paras[i]
            if para["start"] - 1 in protected:
                continue
            if para["start"] - 1 < 1 or js_trim(lines[para["start"] - 2]):
                continue
            found[para["start"] - 1] = {"line": para["start"] - 1, "level": level, "title": scene_title(para["body"]),
                                        "raw_title": None, "repair": "auto-split", "score": round(score, 1),
                                        "reasons": why or ["length"], "opens": para["start"]}
    return found


def apply_lines(text: str, replace: dict) -> str:
    parts = re.split(r"(\r\n|\r|\n)", text)
    for n, value in replace.items():
        parts[(n - 1) * 2] = value
    return "".join(parts)


def build(text: str, name: str, scene_level=None, chapter_level=1, promote=(), long_words=4000, title=None,
          split=None, split_at=(), keep_together=()):
    lines = lines_of(text)
    headings, findings = scan(lines, set(promote))
    level = settle_levels(headings, scene_level, chapter_level, nest=bool(split))
    fixed = repaired_text(text, headings)
    flines = lines_of(fixed)
    if split:
        added = propose_splits(flines, level, split, split_at, keep_together)
        for h in added.values():
            findings.append({"severity": "info", "code": "auto-scene", "line": h["opens"],
                             "message": f"Proposed scene “{h['title']}” (score {h['score']}): {'; '.join(h['reasons'])}.",
                             "fix": "#" * level + " " + h["title"]})
        headings.extend(added.values())
        findings = [f for f in findings if f["code"] != "scene-break"]
        fixed = apply_lines(fixed, {n: "#" * h["level"] + " " + h["title"] for n, h in added.items()})
        flines = lines_of(fixed)
    frames = studio_frames(flines)
    stack, outline, scenes = [], [], []
    by_line = {h["line"]: h for h in headings}
    for h in sorted(headings, key=lambda h: h["line"]):
        while stack and stack[-1]["level"] >= h["level"]:
            stack.pop()
        if stack and h["level"] - stack[-1]["level"] > 1:
            findings.append({"severity": "warning", "code": "skipped-level", "line": h["line"],
                             "message": f"Heading level jumps from {stack[-1]['level']} to {h['level']}."})
        h["path"] = [s["title"] for s in stack]
        h["role"] = "chapter" if h["level"] < level else "scene"
        stack.append(h)
        outline.append({k: h[k] for k in ("line", "level", "role", "title", "path")} | ({"repair": h["repair"]} if h.get("repair") else {})
                       | ({"score": h["score"], "reasons": h["reasons"]} if h.get("repair") == "auto-split" else {}))
    heading_lines = sorted(by_line)
    for k, f in enumerate(frames, 1):
        a, b = f["source_lines"]
        before = [n for n in heading_lines if n < a]
        h = by_line[before[-1]] if before else None
        body = flines[a - 1:b]
        words = sum(len(WORD.findall(x)) for x in body)
        paras = paragraph_count(body)
        scene = {"id": "S%03d" % k, "title": f["title"], "lines": [a, b], "heading_line": h["line"] if h else None,
                 "path": (h["path"] + [h["title"]]) if h else [], "words": words, "paragraphs": paras}
        if h is None:
            findings.append({"severity": "warning", "code": "untitled-prose", "line": a,
                             "message": "Prose before the first heading becomes its own scene titled by its first line."})
        elif h["level"] < level:
            scene["opening"] = True
        if words > long_words:
            findings.append({"severity": "info", "code": "long-scene", "line": a,
                             "message": f"{scene['id']} has {words} words. Consider a scene heading inside it."})
        scenes.append(scene)
    starts = {s["heading_line"] for s in scenes}
    for idx, h in enumerate(sorted(headings, key=lambda h: h["line"])):
        if h["level"] >= level and h["line"] not in starts:
            findings.append({"severity": "warning", "code": "empty-scene", "line": h["line"],
                             "message": f"Scene heading “{h['title']}” has no prose before the next heading, so Studio makes no scene for it."})
    seen = {}
    for s in scenes:
        key = (tuple(s["path"][:-1]), s["title"])
        if key in seen and s["heading_line"]:
            findings.append({"severity": "info", "code": "duplicate-title", "line": s["heading_line"],
                             "message": f"Same title as {seen[key]} in this chapter."})
        seen.setdefault(key, s["id"])
    if not headings:
        findings.append({"severity": "error", "code": "no-headings", "line": 1,
                         "message": "No headings found. Studio's heading import will make a single scene."})
    findings.sort(key=lambda f: (f["line"], f["code"]))
    doc_title = title or next((m.group(1).strip() for m in re.finditer(r"^\ufeff? {0,3}#[ \t]+(.+)$", "\n".join(flines), re.M)), None) or Path(name).stem
    raw = text.encode("utf-8")
    manifest = {
        "format": FORMAT,
        "source": {"name": name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "lines": len(lines),
                   "newlines": newline_style(text), "bom": text.startswith("\ufeff")},
        "repaired": fixed != text,
        "scene_level": level,
        "counts": {"scenes": len(scenes), "chapters": sum(1 for h in headings if h["level"] < level),
                   "studio_heading_mode_before": len(studio_frames(lines)), "studio_paragraph_mode": paragraph_count(lines),
                   "words": sum(s["words"] for s in scenes)},
        "outline": outline,
        "scenes": scenes,
        "findings": findings,
    }
    project = {
        "format": "vns/1", "title": doc_title, "manuscript": fixed,
        "structure": {"sources": [{"name": name, "text": fixed}], "overrides": outline_overrides(flines, level)},
        "frames": [{"id": "F%03d" % k, "title": f["title"], "source_lines": f["source_lines"], "inputs": [],
                    "master": None, "takes": [], "prompt": "", "notes": ""} for k, f in enumerate(frames, 1)],
        "assets": [], "queue": [], "provider": "SpicyAPI",
    }
    return manifest, project, fixed


# ---------------------------------------------------------------- output
def report(m) -> str:
    c, src = m["counts"], m["source"]
    out = [f"# Scene report · {src['name']}", "",
           f"- Source: {src['lines']} lines, {src['bytes']} bytes, newlines {src['newlines']}{', BOM' if src['bom'] else ''}, SHA-256 `{src['sha256'][:16]}…`",
           f"- Scene heading level: {'#' * m['scene_level']} (deeper or equal headings start scenes; shallower ones are chapters)",
           f"- Scenes: **{c['scenes']}** in {c['chapters']} chapter headings, {c['words']} words",
           f"- Studio today: heading import makes {c['studio_heading_mode_before']} scene(s), paragraph import makes {c['studio_paragraph_mode']}",
           f"- Repairs: {'yes, use the repaired copy' if m['repaired'] else 'none needed'}", "", "## Scenes", "",
           "| ID | Lines | Words | Chapter | Title |", "| --- | --- | ---: | --- | --- |"]
    for s in m["scenes"]:
        chapter = " › ".join(s["path"][:-1]) if not s.get("opening") else " › ".join(s["path"])
        out.append(f"| {s['id']} | {s['lines'][0]}–{s['lines'][1]} | {s['words']} | {esc(chapter)} | {esc(s['title'])}{' (opening)' if s.get('opening') else ''} |")
    out += ["", "## Findings", ""]
    if not m["findings"]:
        out.append("None.")
    for f in m["findings"]:
        fix = f" Fix: `{f['fix']}`" if f.get("fix") else ""
        out.append(f"- **{f['severity']}** line {f['line']} `{f['code']}`: {f['message']}{fix}")
    return readable("\n".join(out) + "\n")


def readable(text: str) -> str:
    """Studio's 48-unit title cut can split an emoji. Show U+FFFD for the half."""
    return re.sub("[\ud800-\udfff]", "\ufffd", text)


def esc(s):
    return str(s).replace("|", "\\|")


def worksheet(m) -> str:
    out = [f"# Scene worksheet · {m['source']['name']}", "",
           "Fill one block per scene from its lines only. Leave unknown fields blank. Keep IDs and line ranges unchanged.", ""]
    for s in m["scenes"]:
        out += [f"## {s['id']} · {s['title']}", "", f"- Lines: {s['lines'][0]}–{s['lines'][1]} · {s['words']} words",
                f"- Chapter: {' › '.join(s['path'][:-1] if not s.get('opening') else s['path'])}",
                "- Point of view:", "- Location:", "- Time and light:", "- Visible characters:",
                "- Wardrobe or appearance changes:", "- Recurring objects:", "- Key beats (line numbers):",
                "- Continuity notes:", ""]
    return readable("\n".join(out))


def studio_root():
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "studio_server.py").exists() and (parent / "web").is_dir():
            return parent
    return None


def write(path: Path, data: str, source: Path, force: bool):
    target = path.resolve()
    if target == source.resolve():
        raise Refused(f"refusing to overwrite the manuscript {path}")
    root = studio_root()
    if root and (target == root or root in target.parents):
        raise Refused(f"refusing to write story material inside the Studio checkout: {path}")
    if target.exists():
        if os.path.samefile(target, source):
            raise Refused(f"refusing to overwrite the manuscript through a link: {path}")
        if not force:
            raise Refused(f"{path} exists. Pass --force to replace it.")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Write a new file and rename it over the target, so replacing an output
    # never writes through a hard link into another file.
    fd, temp = tempfile.mkstemp(dir=target.parent, prefix="." + target.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(data)
        os.replace(temp, target)
    except BaseException:
        os.unlink(temp)
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("manuscript", type=Path)
    ap.add_argument("--scene-level", type=int, choices=range(1, 7), help="heading level that starts a scene (default: deepest used)")
    ap.add_argument("--chapter-level", type=int, choices=range(1, 7), default=1, help="level for promoted chapter labels (default 1)")
    ap.add_argument("--promote", default="", help="comma list of bold,labels,breaks to turn into headings in the repaired copy")
    ap.add_argument("--split", choices=sorted(DENSITY), help="propose likely scene breaks at this density and add them to the repaired copy")
    ap.add_argument("--split-at", default="", help="comma list of paragraph first lines that must start a scene (with --split)")
    ap.add_argument("--keep-together", default="", help="comma list of paragraph first lines that must not start a scene (with --split)")
    ap.add_argument("--long-words", type=int, default=4000, help="report scenes longer than this")
    ap.add_argument("--title", help="project title (default: first # heading, else file name)")
    ap.add_argument("--report", type=Path, help="write the Markdown report here instead of stdout")
    ap.add_argument("--manifest", type=Path, help="write the JSON scene manifest")
    ap.add_argument("--worksheet", type=Path, help="write a per-scene worksheet for the agent to fill in")
    ap.add_argument("--fixed", type=Path, help="write the repaired manuscript copy (same line numbers)")
    ap.add_argument("--project", type=Path, help="write a vns/1 project for Studio's Restore project")
    ap.add_argument("--fail-on", choices=["error", "warning", "never"], default="error")
    ap.add_argument("--force", action="store_true", help="replace existing output files")
    a = ap.parse_args(argv)
    promote = {p for p in a.promote.split(",") if p}
    bad = promote - {"bold", "labels", "breaks"}
    if bad:
        ap.error("unknown --promote value: " + ", ".join(sorted(bad)))
    try:
        text = a.manuscript.read_bytes().decode("utf-8")
    except OSError as e:
        print(f"cannot read {a.manuscript}: {e.strerror}", file=sys.stderr)
        return 2
    except UnicodeDecodeError:
        print(f"{a.manuscript} is not UTF-8. Save it as UTF-8 and try again.", file=sys.stderr)
        return 2
    if not js_trim(text):
        print("The manuscript is empty.", file=sys.stderr)
        return 2
    try:
        split_at = [int(x) for x in a.split_at.split(",") if x.strip()]
        keep = [int(x) for x in a.keep_together.split(",") if x.strip()]
    except ValueError:
        ap.error("--split-at and --keep-together take line numbers")
    if (split_at or keep) and not a.split:
        ap.error("--split-at and --keep-together need --split")
    manifest, project, fixed = build(text, a.manuscript.name, a.scene_level, a.chapter_level, promote, a.long_words,
                                     a.title, a.split, split_at, keep)
    try:
        if a.manifest:
            write(a.manifest, json.dumps(manifest, ensure_ascii=True, indent=1) + "\n", a.manuscript, a.force)
        if a.worksheet:
            write(a.worksheet, worksheet(manifest), a.manuscript, a.force)
        if a.fixed:
            write(a.fixed, fixed, a.manuscript, a.force)
        if a.project:
            write(a.project, json.dumps(project, ensure_ascii=True) + "\n", a.manuscript, a.force)
        if a.report:
            write(a.report, report(manifest), a.manuscript, a.force)
    except Refused as e:
        print(e, file=sys.stderr)
        return 2
    except OSError as e:
        print(f"cannot write {e.filename or 'output'}: {e.strerror or e}", file=sys.stderr)
        return 2
    if not a.report:
        sys.stdout.write(report(manifest))
    if manifest["repaired"] and a.project and not a.fixed:
        print("note: the project contains the repaired manuscript. Keep a copy with --fixed.", file=sys.stderr)
    levels = {"error": {"error"}, "warning": {"error", "warning"}, "never": set()}[a.fail_on]
    return 1 if any(f["severity"] in levels for f in manifest["findings"]) else 0


if __name__ == "__main__":
    sys.exit(main())
