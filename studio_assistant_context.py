"""Resolve writer-selected context from trusted rules and a single disk revision."""
import hashlib
import json
import re

from fastapi import HTTPException
from pydantic import Field
from typing import Literal

import studio_inference as inference
import studio_skill
from studio_settings import Strict


class Target(Strict):
    task: Literal["references", "scenes"]
    id: str = Field(min_length=1, max_length=256)


class Picture(Target):
    digest: str = Field(pattern="^[a-f0-9]{64}$")
    version: str = Field(max_length=64)


def catalog():
    rules = studio_skill.build()
    manuscript = studio_skill.SKILL.parent.parent / "manuscript-preprocessor/SKILL.md"
    raw = manuscript.read_bytes()
    return {
        "storyboard": dict(name="Storyboard beat selection", version=rules["version"],
                           digest=rules["digest"], text=rules["sections"]["beat_selection"]),
        "outline": dict(name="Manuscript headings", version=hashlib.sha256(raw).hexdigest()[:10],
                        digest=hashlib.sha256(raw).hexdigest(), text=raw.decode().split("# Manuscript pre-processor\n")[1].split("## 1.")[0])
    }


def vision(profile):
    return profile.provider not in inference.COMMANDS and bool(re.search(
        r"(?:^|/)(?:gpt-4o|gpt-4\.1|gpt-5|o[34]|claude-(?:3|sonnet|opus|haiku)|gemini-[23]|grok-(?:[24]|vision)|qwen[^/]*-vl)(?:[.:-]|$)",
        profile.model.strip(), re.I))


def raster(store, key, digest):
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise HTTPException(422, "Invalid image digest.")
    path = store.disk.media(key, digest)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 25_000_000:
        raise HTTPException(422, "Local image unavailable. Restore the media first.")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise HTTPException(422, "Damaged image. Restore the media first.")
    return inference.image_data(raw)


def pictures(store, key, selected, refs, turn, profile):
    if turn.images and not vision(profile):
        raise HTTPException(422, "Choose a vision-capable analysis model or clear image access.")
    result = []
    for item in turn.images:
        owner = (refs if item.task == "references" else selected).get(item.id)
        if owner is None:
            raise HTTPException(422, "Image outside selection.")
        image = (owner.get("master") or (owner if item.task == "references" else {})) if item.version == "master" else next(
            (t["image"] for t in owner.get("takes", []) if t.get("version") == item.version), {})
        if image.get("sha256") != item.digest:
            raise HTTPException(409, "Image changed. Select it again.")
        result.append(raster(store, key, item.digest))
        if sum(map(len, result)) > 32_000_000:
            raise HTTPException(413, "Select fewer or smaller images.")
    return result


def cited(record):
    """Current facts as web/references.js cites them: drop stale facts, then let a saved correction
    replace the latest ongoing value. Temporary and changed facts keep their own value."""
    facts = [dict(f) for f in record.get("facts", []) if not f.get("stale")]
    edits = record.get("edits")
    for field, value in (edits.items() if isinstance(edits, dict) else ()):
        key = str(field).lower()
        persistent = [f for f in facts if str(f.get("field")).lower() == key and f.get("scope") not in ("temporary", "change")]
        if persistent:
            persistent[-1].update(value=value, provenance="user-defined")
        else:
            facts.append(dict(field=field, value=value, provenance="user-defined", scope="persistent", timeline="main"))
    return facts


def reference_evidence(asset, project):
    records = (project.get("production") or {}).get("records", [])
    facts = [dict(name=r.get("name"), field=f.get("field"), value=f.get("value"), timeline=f.get("timeline"),
                  scope=f.get("scope"))
             for r in records if r.get("id") in asset.get("records", []) or r.get("id") == asset.get("record") or
             (r.get("reference") or {}).get("asset") == asset["id"] for f in cited(r)]
    return dict(id=asset["id"], label=asset.get("label"), prompt=(asset.get("prompt") or {}).get("text", ""),
                depends=asset.get("depends", []), facts=facts, master=asset.get("sha256"),
                takes=[t.get("version","legacy") for t in asset.get("takes", [])])


def segments(details, references):
    """Keep identical evidence together and preserve manifest order across bounded calls."""
    groups, group, size = [], [], 0
    for frame in details.values():
        weight = len(json.dumps(frame, ensure_ascii=False).encode())
        if group and (size + weight > 46_000 or len(group) >= 12):
            groups.append(group)
            group, size = [], 0
        group.append(frame)
        size += weight
    if group:
        groups.append(group)
    refs = []
    group, size = [], 0
    for ref in references:
        weight = len(json.dumps(ref, ensure_ascii=False).encode())
        if group and (size + weight > 18_000 or len(group) >= 25):
            refs.append(group)
            group, size = [], 0
        group.append(ref)
        size += weight
    if group:
        refs.append(group)
    return [(groups[i] if i < len(groups) else [], refs[i] if i < len(refs) else [])
            for i in range(max(len(groups), len(refs)))]
