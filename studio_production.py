"""Phase 3C. Server-owned production records with previewed, revision-checked commits.

Routes follow docs/PHASE-3.md: analysis/compare and analysis/{id}/commit, analysis results and conflicts,
entities/{type}, entities/merge, entities/split, PATCH entities/{type}/{id}, evidence and continuity/state.
"""
from copy import deepcopy
from datetime import datetime, timezone
import json
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException, Request
from pydantic import Field, ValidationError
from starlette.concurrency import run_in_threadpool

from studio_records import PREFIX, Strict, dump, Fact, Run, consolidate, verify

KINDS = list(PREFIX)
VISUAL = ("character", "location", "wardrobe", "object")
KEYED = ("relationship", "event", "beat", "anchor")
STATUSES = ("draft", "approved", "rejected", "removed", "merged")
PRIORITIES = ("essential", "high", "normal", "low", "excluded")
HISTORY = 50


def fold(value):
    return str(value or "").casefold()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def empty():
    return dict(version=1, revision=0, fingerprint=None, next={}, records=[], issues=[], runs=[], changed=[], history=[])


def sig(f):
    return (fold(f["field"]), f["value"], f["passage"], f["start"])


def names(r):
    return [fold(n) for n in [r["name"], *r["aliases"]]]


def locked(r, field):
    return r["locked"] or fold(field) in {fold(x) for x in r["locks"]}


def conflict(message):
    raise HTTPException(409, message)


def check(ok, message):
    if not ok:
        raise HTTPException(422, message)


def find(ws, key):
    for r in ws["records"]:
        if r["id"] == key:
            return r
    return None


def allocate(ws, prefix):
    taken = {x["id"] for x in ws["records"] + ws["issues"]}
    n = ws["next"].get(prefix, 0)
    while True:
        n += 1
        key = f"{prefix}{n:03}"
        if key not in taken:
            ws["next"][prefix] = n
            return key


def record(ws, kind, name):
    r = dict(id=allocate(ws, PREFIX[kind]), kind=kind, name=name, status="draft", locked=False, locks=[], edits={},
             aliases=[], facts=[], source=None, target=None, reference=dict(priority=None, asset=None))
    ws["records"].append(r)
    return r


def follow(ws, r):
    seen = set()
    while r and r["status"] == "merged" and r["id"] not in seen:
        seen.add(r["id"])
        r = find(ws, r.get("into"))
    return r


def shape(r):
    assert isinstance(r["id"], str) and r["id"].rstrip("0123456789").isalpha()
    assert r["kind"] in KINDS and r["status"] in STATUSES and isinstance(r["name"], str)
    assert isinstance(r["locked"], bool) and all(isinstance(r.get(k), (str, type(None))) for k in ("source", "target", "into"))
    assert isinstance(r["edits"], dict) and all(isinstance(v, str) for v in r["edits"].values())
    assert all(isinstance(x, list) for x in (r["facts"], r["aliases"], r["locks"]))
    assert all(isinstance(x, str) for x in r["aliases"] + r["locks"])
    ref = r["reference"]
    assert isinstance(ref, dict) and ref["priority"] in (None, *PRIORITIES) and isinstance(ref["asset"], (str, type(None)))
    assert "merges" not in r or isinstance(r["merges"], list)
    for f in r["facts"]:
        assert all(isinstance(f[k], str) for k in ("field", "value", "passage", "quote", "provenance", "scope", "timeline"))
        assert isinstance(f["start"], int) and isinstance(f["end"], int) and 0 <= f["start"] <= f["end"]


def validate(ws):
    """Imported records are untrusted. Reject shapes later code relies on."""
    try:
        assert isinstance(ws, dict) and ws.get("version") == 1
        assert isinstance(ws["revision"], int) and ws["revision"] >= 0 and isinstance(ws["next"], dict)
        for key in ("records", "issues", "runs", "changed", "history"):
            assert isinstance(ws[key], list)
        ids = set()
        for r in ws["records"]:
            shape(r)
            assert r["id"] not in ids
            for m in r.get("merges", []):
                assert isinstance(m, dict) and isinstance(m["asset"], bool)
                shape(m["record"])
                assert all(isinstance(m[k], list) for k in ("facts", "aliases", "edits", "links"))
                assert all(isinstance(x, list) and len(x) == 4 for x in m["facts"])
                assert all(isinstance(x, list) and len(x) == 2 and all(isinstance(y, str) for y in x) for x in m["links"])
            ids.add(r["id"])
        for i in ws["issues"]:
            assert isinstance(i["id"], str) and i["id"] not in ids and isinstance(i["reason"], str)
            ids.add(i["id"])
    except (AssertionError, KeyError, TypeError, AttributeError):
        check(False, "Invalid production records.")
    return ws


# Reconcile a completed run with committed records. A run replaces evidence only within its scope,
# focus and categories. Locked records and fields, manual facts and edits, statuses and references survive.
def adopt(ws, draft, selected=None):
    out = deepcopy(ws)
    o = draft.get("options") or {}
    scope = set(o.get("scope") or [])
    focus = {fold(n) for n in o.get("focus") or []}
    categories = set(o.get("categories") or KINDS)

    def replaces(r, f):
        return (r["kind"] in categories and (not scope or f["passage"] in scope)
                and (not focus or any(n in focus for n in names(r))) and not f.get("manual"))

    carried = {(t["entity"], t["start"], t["field"], t["value"]) for t in draft.get("timeline", [])}
    incoming, ids = {}, {}
    partial = selected is not None and len(selected) < len(draft.get("entities", []))
    if selected is not None:
        wanted = set(selected)
        entities = [e for e in draft["entities"] if e["id"] in wanted]
        check(len(wanted) == len(entities) == len(selected) and wanted, "Select valid proposal IDs.")
        citations = {(f["passage"], f["name"], f["field"]) for e in entities for f in e["facts"]}
        draft = dict(draft, entities=entities, conflicts=[
            c for c in draft.get("conflicts", []) if (c["passage"], c["name"], c["field"]) in citations])
    for e in draft.get("entities", []):
        if not e.get("facts"):
            continue
        first = e["facts"][0]
        match = None
        for r in out["records"]:
            if (r["kind"] == e["kind"] and r["status"] != "merged" and fold(e["name"]) in names(r)
                    and (e["kind"] not in KEYED or any(f["passage"] == first["passage"] and fold(f["field"]) == fold(first["field"])
                                                       and f["value"] == first["value"] for f in r["facts"]))):
                match = r
                break
        r = follow(out, match) or record(out, e["kind"], e["name"])
        ids[e["id"]] = r["id"]
        for f in e["facts"]:
            incoming.setdefault(r["id"], []).append(dict(
                {k: f[k] for k in ("field", "value", "passage", "chapter", "scene", "quote", "start", "end", "provenance",
                                   "confidence", "scope", "timeline", "time", "name")},
                model=(draft.get("profile") or {}).get("model"), run=draft.get("run"),
                state=f["provenance"] == "explicit" and (e["id"], f["start"], f["field"], f["value"]) in carried))
    for r in out["records"]:
        if r["locked"] or r["status"] == "merged":
            continue
        # Rejecting or omitting a proposal cannot remove the old record's evidence.
        if selected is not None and r["id"] not in incoming:
            continue
        before = len(r["facts"])
        kept = [f for f in r["facts"] if not replaces(r, f) or locked(r, f["field"])]
        seen = {sig(f) for f in kept}
        for f in incoming.get(r["id"], []):
            if not locked(r, f["field"]) and sig(f) not in seen:
                seen.add(sig(f))
                kept.append(f)
        kept.sort(key=lambda f: f["start"])
        r["facts"] = kept
        if before and not kept and not r["edits"]:
            if r["status"] == "approved":
                r["review"] = True
            elif r["status"] == "draft":
                r["status"] = "removed"
    aliases(out)
    known = {(i["reason"], i["passage"], fold(i["name"]), fold(i["field"])) for i in out["issues"]}

    def flag(reason, passage, name, field, previous=None):
        key = (reason, passage, fold(name), fold(field))
        if key not in known:
            known.add(key)
            out["issues"].append(dict(id=allocate(out, "CONFLICT"), reason=reason, passage=passage, name=name,
                                      field=field, previous=previous, status="open"))
    for e in draft.get("entities", []):
        r = find(out, ids.get(e["id"]))
        if not r or r["locked"]:
            continue
        for link in ("source", "target"):
            if e.get(link) in ids:
                r[link] = ids[e[link]]
            elif not r.get(link) and (link == "source" and e["kind"] in ("relationship", "wardrobe")
                                      or link == "target" and e["kind"] == "relationship"):
                # A category-only run has no character entities. Link to the committed character by name or alias.
                name = e["name"] if link == "source" else e["facts"][0]["value"]
                found = characters(out, name)
                if len(found) == 1:
                    r[link] = found[0]["id"]
                elif len(found) > 1:
                    first = e["facts"][0]
                    flag("Ambiguous relationship target" if link == "target" else "Ambiguous character link",
                         first["passage"], first["name"], first["field"])
    for c in draft.get("conflicts", []):
        flag(c["reason"], c["passage"], c["name"], c["field"], c.get("previous"))
    if partial or scope or focus or categories != set(KINDS):
        recheck(out, flag)
    if not partial:
        out["changed"] = [p for p in out["changed"] if scope and p not in scope]
    out["runs"] = ([x for x in out["runs"] if x != draft.get("run")] + [draft.get("run")])[-50:]
    out["fingerprint"] = draft.get("fingerprint")
    return out


def characters(ws, name):
    return [r for r in ws["records"] if r["kind"] == "character" and r["status"] in ("draft", "approved")
            and fold(name) in names(r)]


def aliases(ws):
    """Explicit alias citations join the record's names unless locked or claimed by another character."""
    for r in ws["records"]:
        if r["kind"] != "character" or r["status"] not in ("draft", "approved") or locked(r, "alias"):
            continue
        for f in r["facts"]:
            if (fold(f["field"]) == "alias" and f["provenance"] == "explicit" and not f.get("stale")
                    and fold(f["value"]) not in names(r) and not characters(ws, f["value"])):
                r["aliases"].append(f["value"])


def recheck(ws, flag):
    """A partial run saw only its own passages. Check persistent values against all retained evidence."""
    owners = {}
    for r in ws["records"]:
        if r["kind"] == "character" and r["status"] in ("draft", "approved"):
            for n in names(r):
                owners.setdefault(n, set()).add(r["id"])
    for r in ws["records"]:
        if r["status"] not in ("draft", "approved"):
            continue
        prior = {}
        for f in sorted(r["facts"], key=lambda f: f["start"]):
            if (not f.get("state") or f.get("stale") or f["provenance"] != "explicit"
                    or f["scope"] not in ("persistent", "change") or fold(f["field"]) == "alias"):
                continue
            value = fold(f["value"])
            if r["kind"] == "object" and fold(f["field"]) == "owner" and len(owners.get(value, ())) == 1:
                value = next(iter(owners[value]))
            key = (f["timeline"], fold(f["field"]))
            if key in prior and prior[key][0] != value and f["scope"] != "change":
                flag("Unexplained change", f["passage"], f["name"], f["field"], prior[key][1]["passage"])
                if not r["locked"] and not locked(r, f["field"]):
                    f["state"] = False
                continue
            prior[key] = (value, f)


def quoted(text, start, end, quote):
    """Citation offsets count UTF-16 code units."""
    units = text.encode("utf-16-le", "surrogatepass")
    return 0 <= start <= end and 2 * end <= len(units) and units[2 * start:2 * end].decode("utf-16-le", "surrogatepass") == quote


def moved(f, old, new, text):
    """A fact moves with its passage after an exact quote check. Returns False when it becomes stale."""
    a, b = old.get(f["passage"]), new.get(f["passage"])
    start = b["start"] + f["start"] - a["start"] if a and b else -1
    end = start + f["end"] - f["start"]
    if start < 0 or not quoted(text, start, end, f["quote"]):
        f["stale"] = True
        return False
    f.update(start=start, end=end, chapter=b["chapter"], scene=b["scene"])
    return True


# Move citations after a manuscript revision. A fact moves with its passage after an exact quote check.
# Others become stale and their records are marked for rechecking. Nothing is rewritten.
def rebase(ws, before, after, text):
    old = {p["id"]: p for p in before}
    new = {p["id"]: p for p in after}
    for r in ws["records"]:
        renamed = {}
        for f in r["facts"]:
            if f.get("stale"):
                continue
            was = sig(f)
            if moved(f, old, new, text):
                renamed[was] = sig(f)
            else:
                r["review"] = True
        # Keep merge undo data in step with the moved citations.
        for m in r.get("merges", []):
            m["facts"] = [list(renamed.get(tuple(x), x)) for x in m["facts"]]
            for f in m["record"]["facts"]:
                if not f.get("stale"):
                    moved(f, old, new, text)
    for i in ws["issues"]:
        if i["status"] == "open" and i["passage"] not in new:
            i["status"] = "stale"
    fresh = [p["id"] for p in after if p["id"] not in old]
    ws["changed"] = list(dict.fromkeys([p for p in ws["changed"] if p in new] + fresh))
    ws["fingerprint"] = None
    return ws


def diff(before, after):
    """Added, changed, removed and newly stale facts, plus records added and removed."""
    result = dict(added=[], changed=[], removed=[], stale=[], records=dict(added=[], removed=[]))
    old = {r["id"]: r for r in before["records"]}
    live = ("draft", "approved")
    for r in after["records"]:
        prior = old.get(r["id"])
        if not prior and r["status"] in live:
            result["records"]["added"].append(r["id"])
        if prior and prior["status"] in live and r["status"] not in live:
            result["records"]["removed"].append(r["id"])
        was = {sig(f): f for f in (prior or {}).get("facts", [])}
        now_ = {sig(f): f for f in r["facts"]}
        gone = [f for k, f in was.items() if k not in now_]

        def label(f):
            return dict(record=r["id"], name=r["name"], kind=r["kind"], field=f["field"], value=f["value"],
                        passage=f["passage"], start=f["start"], end=f["end"])
        for k, f in now_.items():
            if f.get("stale") and not was.get(k, {}).get("stale"):
                result["stale"].append(label(f))
            if k in was:
                continue
            match = next((g for g in gone if g["passage"] == f["passage"] and fold(g["field"]) == fold(f["field"])), None)
            if match:
                gone.remove(match)
                result["changed"].append(dict(label(f), previous=match["value"]))
            else:
                result["added"].append(label(f))
        result["removed"] += [label(f) for f in gone]
    return result


def values(r):
    out = {}
    for f in sorted(r["facts"], key=lambda f: f["start"]):
        if f.get("stale") or fold(f["field"]) == "alias":
            continue
        prior = out.get(fold(f["field"]))
        if not prior or f.get("state") or not prior["state"]:
            out[fold(f["field"])] = dict(field=f["field"], value=f["value"], provenance=f["provenance"],
                                         state=bool(f.get("state")), passage=f["passage"])
    for field, value in r["edits"].items():
        out[fold(field)] = dict(field=field, value=value, provenance="user-defined", state=True, passage=None)
    return list(out.values())


def state_at(ws, end, thread):
    state = {}
    for r in ws["records"]:
        if r["status"] not in ("draft", "approved"):
            continue
        for f in r["facts"]:
            if (not f.get("state") or f.get("stale") or f["start"] >= end or f["timeline"] != thread
                    or f["scope"] not in ("persistent", "change") or fold(f["field"]) == "alias"):
                continue
            key = (r["id"], fold(f["field"]))
            if key not in state or state[key]["start"] <= f["start"]:
                state[key] = dict(record=r["id"], name=r["name"], field=f["field"], value=f["value"],
                                  passage=f["passage"], start=f["start"], provenance=f["provenance"])
        for field, value in r["edits"].items():
            state[(r["id"], fold(field))] = dict(record=r["id"], name=r["name"], field=field, value=value,
                                                 passage=None, start=None, provenance="user-defined")
    return list(state.values())


# Request bodies.
class Base(Strict):
    project: str = Field(min_length=1, max_length=256)
    revision: int = Field(ge=0)


class Passage(Strict):
    id: str = Field(pattern=r"^P[0-9]{6,12}$")
    chapter: str = Field(pattern=r"^CH[0-9]{3,12}$")
    scene: str = Field(pattern=r"^SC[0-9]{3,12}$")
    start: int = Field(ge=0)
    end: int = Field(ge=0)


class Source(Strict):
    manuscript: str = Field(max_length=2000000)
    passages: list[Passage] = Field(max_length=100000)


class Compare(Base):
    selected: list[str] | None = Field(default=None, min_length=1, max_length=100000)
    fingerprint: str | None = None
    restored: Run | None = None
    facts: list[Fact] | None = Field(default=None, max_length=100000)
    run: str | None = Field(default=None, pattern=r"^[a-f0-9-]{36}$")
    before: Source | None = None
    after: Source | None = None


class Create(Base):
    name: str = Field(min_length=1, max_length=160)
    fields: dict[str, str] = Field(default_factory=dict, max_length=100)


class Merge(Base):
    ids: list[str] = Field(min_length=2, max_length=100)


class Split(Base):
    id: str
    facts: list[int] = Field(default_factory=list, max_length=10000)
    name: str = Field(default="", max_length=160)
    merged: str | None = None


class Patch(Base):
    name: str | None = Field(default=None, max_length=160)
    fields: dict[str, str] | None = Field(default=None, max_length=100)
    locks: list[str] | None = Field(default=None, max_length=100)
    locked: bool | None = None
    status: Literal["draft", "approved", "rejected", "removed"] | None = None
    priority: Literal["", "essential", "high", "normal", "low", "excluded"] | None = None
    asset: str | None = Field(default=None, max_length=256)
    reviewed: bool | None = None
    stale: Literal["remove"] | None = None
    resolution: Literal["change", "keep", "dismiss", "open"] | None = None


def parse(model, raw):
    try:
        return model.model_validate_json(raw)
    except ValidationError:
        check(False, "Check the request fields.")


class Production:
    def __init__(self, jobs, analysis):
        self.jobs, self.analysis = jobs, analysis
        with jobs.db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS production(project TEXT PRIMARY KEY, revision INTEGER, data TEXT)")
            db.execute("""CREATE TABLE IF NOT EXISTS comparisons(
                id TEXT PRIMARY KEY, project TEXT, base INTEGER, summary TEXT, data TEXT)""")

    @staticmethod
    def load(db, project):
        row = db.execute("SELECT data FROM production WHERE project=?", (project,)).fetchone()
        return json.loads(row["data"]) if row else empty()

    def read(self, project):
        with self.jobs.db() as db:
            return self.load(db, project)

    def change(self, body, action, summary, mutate):
        """Apply one mutation to the committed records if the caller saw the current revision."""
        with self.jobs.db() as db:
            ws = self.load(db, body.project)
            if ws["revision"] != body.revision:
                conflict("Production records changed. Reload them and try again.")
            result = mutate(ws)
            self.publish(db, body.project, ws, action, summary)
        return dict(production=ws, result=result)

    @staticmethod
    def publish(db, project, ws, action, summary):
        ws["revision"] += 1
        ws["history"] = (ws["history"] + [dict(revision=ws["revision"], date=now(), action=action, summary=summary)])[-HISTORY:]
        db.execute("INSERT OR REPLACE INTO production VALUES(?,?,?)", (project, ws["revision"], dump(ws)))
        db.execute("DELETE FROM comparisons WHERE project=?", (project,))

    def restore(self, project, raw):
        """Seed a project's records from its portable JSON, only when the server holds none."""
        try:
            ws = validate(json.loads(raw))
        except ValueError:
            check(False, "Invalid production records.")
        with self.jobs.db() as db:
            if db.execute("SELECT 1 FROM production WHERE project=?", (project,)).fetchone():
                conflict("This project already has production records on the server. Reload them.")
            db.execute("INSERT INTO production VALUES(?,?,?)", (project, ws["revision"], dump(ws)))
        return ws

    # Preview a run or a manuscript revision against the committed records. Commit applies it unchanged.
    def compare(self, raw):
        body = parse(Compare, raw)
        if body.run:
            check(not body.before and not body.after, "Compare a run or a revision, not both.")
            with self.jobs.db() as db:
                row = db.execute("SELECT project,result FROM analysis_runs WHERE id=? AND state='complete'",
                                 (body.run,)).fetchone()
            if row and row["project"] == body.project:
                draft = json.loads(row["result"])
            else:
                # A portable backup has no matching run in this server. Rebuild evidence
                # from the source, never trust imported offsets, IDs or record links.
                src = body.restored
                check(src and src.id == body.run and src.project == body.project and body.facts,
                      "No completed analysis for this project.")
                try:
                    parts = list(src.parts())
                    facts = []
                    for i in range(0, len(body.facts), 1000):
                        chunk = body.facts[i:i+1000]
                        valid, bad = verify(dump({"facts":[f.model_dump() for f in chunk]}), parts, src.options)
                        check(not bad and len(valid) == len(chunk), "Invalid restored evidence.")
                        facts.extend(valid)
                    draft = dict(run=body.run, fingerprint=src.fingerprint(), options=src.options.model_dump(),
                                 **consolidate(facts))
                except ValueError:
                    raise HTTPException(422, "Invalid restored manuscript.") from None
            if body.fingerprint is not None and body.fingerprint != draft["fingerprint"]:
                conflict("The manuscript changed. Start a fresh analysis.")
            base = draft["options"].get("base_revision")
            if base is not None and base != body.revision:
                conflict("Production records changed during analysis. Start a fresh analysis.")
            summary = "Apply analysis · " + (f"{len(draft['options'].get('scope') or [])} passages"
                                              if draft["options"].get("scope") else "whole manuscript")
        else:
            check(body.before and body.after, "Send the previous and revised outline.")
            summary = "Manuscript revision"
        with self.jobs.db() as db:
            ws = self.load(db, body.project)
            if ws["revision"] != body.revision:
                conflict("Production records changed. Reload them and try again.")
            if body.run:
                proposed = adopt(ws, draft, body.selected)
            else:
                proposed = rebase(deepcopy(ws), [p.model_dump() for p in body.before.passages],
                                  [p.model_dump() for p in body.after.passages], body.after.manuscript)
            key = str(uuid4())
            db.execute("DELETE FROM comparisons WHERE project=?", (body.project,))
            db.execute("INSERT INTO comparisons VALUES(?,?,?,?,?)", (key, body.project, ws["revision"], summary, dump(proposed)))
        preview = diff(ws, proposed)
        preview["changed_passages"] = [p for p in proposed["changed"] if p not in ws["changed"]]
        preview["locked"] = [r["id"] for r in ws["records"] if r["locked"]]
        return dict(id=key, base=ws["revision"], summary=summary, preview=preview)

    def commit(self, key, revision):
        with self.jobs.db() as db:
            row = db.execute("SELECT * FROM comparisons WHERE id=?", (key,)).fetchone()
            if not row:
                conflict("This preview is no longer current. Compare again.")
            ws = self.load(db, row["project"])
            if ws["revision"] != row["base"] or revision != row["base"]:
                conflict("Production records changed since this preview. Compare again.")
            proposed = json.loads(row["data"])
            proposed["revision"], proposed["history"] = ws["revision"], ws["history"]
            self.publish(db, row["project"], proposed, "commit", row["summary"])
        return dict(production=proposed)

    def create(self, kind, raw):
        body = parse(Create, raw)
        check(kind in KINDS, "Unknown record type.")

        def mutate(ws):
            r = record(ws, kind, body.name.strip())
            r["edits"] = {k.strip(): v.strip() for k, v in body.fields.items() if k.strip() and v.strip()}
            return r["id"]
        return self.change(body, "create", f"Create {kind} {body.name.strip()}", mutate)

    def merge(self, raw):
        body = parse(Merge, raw)

        def mutate(ws):
            rows = [find(ws, key) for key in body.ids]
            check(all(rows) and len(set(body.ids)) == len(body.ids), "Unknown record.")
            check(len({r["kind"] for r in rows}) == 1 and rows[0]["kind"] in VISUAL,
                  "Merge characters, locations, wardrobes or objects of one kind.")
            check(not any(r["locked"] or r["status"] == "merged" for r in rows), "Unlock the records first.")
            target, rest = rows[0], rows[1:]
            for r in rest:
                # Keep what the merge added so entities/split can undo it exactly.
                entry = dict(record=deepcopy(r), facts=[], aliases=[], edits=[], asset=False, links=[])
                seen = {sig(f) for f in target["facts"]}
                for f in r["facts"]:
                    if sig(f) not in seen:
                        target["facts"].append(f)
                        entry["facts"].append(list(sig(f)))
                for n in [r["name"], *r["aliases"]]:
                    if fold(n) not in names(target):
                        target["aliases"].append(n)
                        entry["aliases"].append(n)
                for k, v in r["edits"].items():
                    if k not in target["edits"]:
                        target["edits"][k] = v
                        entry["edits"].append(k)
                if not target["reference"]["asset"] and r["reference"]["asset"]:
                    target["reference"]["asset"] = r["reference"]["asset"]
                    entry["asset"] = True
                for x in ws["records"]:
                    for link in ("source", "target"):
                        if x.get(link) == r["id"]:
                            x[link] = target["id"]
                            entry["links"].append([x["id"], link])
                r.update(status="merged", into=target["id"])
                target.setdefault("merges", []).append(entry)
            target["facts"].sort(key=lambda f: f["start"])
            return target["id"]
        return self.change(body, "merge", f"Merge {', '.join(body.ids[1:])} into {body.ids[0]}", mutate)

    def split(self, raw):
        body = parse(Split, raw)

        def mutate(ws):
            r = find(ws, body.id)
            check(r and r["status"] != "merged", "Unknown record.")
            check(not r["locked"], "Unlock the record first.")
            if body.merged:
                # Undo a merge: restore the absorbed record as it was and remove what it contributed.
                entry = next((m for m in r.get("merges", []) if m["record"]["id"] == body.merged), None)
                check(entry, "That record was not merged here.")
                added = {tuple(x) for x in entry["facts"]}
                r["facts"] = [f for f in r["facts"] if sig(f) not in added]
                r["aliases"] = [a for a in r["aliases"] if a not in entry["aliases"]]
                for k in entry["edits"]:
                    r["edits"].pop(k, None)
                if entry["asset"]:
                    r["reference"]["asset"] = None
                for key, link in entry["links"]:
                    if find(ws, key):
                        find(ws, key)[link] = body.merged
                ws["records"] = [entry["record"] if x["id"] == body.merged else x for x in ws["records"]]
                r["merges"].remove(entry)
                if not r["merges"]:
                    del r["merges"]
                return body.merged
            pick = set(body.facts)
            check(pick and pick < set(range(len(r["facts"]))), "Select some, but not all, evidence to split.")
            copy = record(ws, r["kind"], body.name.strip() or r["name"] + " (split)")
            copy["facts"] = [f for i, f in enumerate(r["facts"]) if i in pick]
            copy["source"] = r["source"]
            r["facts"] = [f for i, f in enumerate(r["facts"]) if i not in pick]
            return copy["id"]
        action = f"Undo merge of {body.merged}" if body.merged else f"Split {body.id}"
        return self.change(body, "split", action, mutate)

    def patch(self, kind, key, raw):
        body = parse(Patch, raw)

        def mutate(ws):
            if kind == "conflict":
                issue = next((i for i in ws["issues"] if i["id"] == key), None)
                check(issue and body.resolution, "Unknown issue or resolution.")
                for r in ws["records"]:
                    if fold(issue["name"]) not in names(r):
                        continue
                    for f in r["facts"]:
                        if (f["passage"] != issue["passage"] or fold(f["field"]) != fold(issue["field"])
                                or f["provenance"] != "explicit"):
                            continue
                        if "accepted" in f:
                            # A different decision replaces an earlier acceptance: restore the cited fact.
                            f.update(f.pop("accepted"))
                        if body.resolution == "change":
                            check(not locked(r, issue["field"]), f"Unlock {issue['field']} on {r['id']} first.")
                            # Accept the later value as an explicit transition from this passage on.
                            f["accepted"] = dict(scope=f["scope"], state=bool(f.get("state")))
                            f.update(scope="change", state=True)
                issue["status"] = "open" if body.resolution == "open" else "dismissed" if body.resolution == "dismiss" else "resolved"
                issue["resolution"] = {"change": "Accepted as a change", "keep": "Kept earlier state",
                                       "dismiss": "Dismissed", "open": None}[body.resolution]
                issue["date"] = now()
                return key
            r = find(ws, key)
            check(r and r["kind"] == kind, "Unknown record.")
            check(r["status"] != "merged", f"{key} was merged into {r.get('into')}. Split it back out first.")
            if body.locked is not None:
                r["locked"] = body.locked
            if body.status:
                check(not (r["locked"] and body.status in ("removed", "rejected")), f"Unlock {key} first.")
                r["status"] = body.status
            if body.name is not None and body.name.strip() and body.name.strip() != r["name"]:
                check(not r["locked"], f"Unlock {key} before renaming.")
                if r["name"] not in r["aliases"]:
                    r["aliases"].append(r["name"])
                r["name"] = body.name.strip()
            current = {fold(v["field"]): v for v in values(r)}
            for field, raw_value in (body.fields or {}).items():
                value, prior = raw_value.strip(), current.get(fold(field.strip()))
                field = field.strip()
                if not field or value == (prior or {}).get("value", ""):
                    continue
                check(not locked(r, field), f"Unlock {field} on {key} first.")
                for k in [k for k in r["edits"] if fold(k) == fold(field)]:
                    del r["edits"][k]
                if value:
                    r["edits"][(prior or {}).get("field") or field] = value
            if body.locks is not None:
                r["locks"] = list(dict.fromkeys(x for x in body.locks if x.strip()))
            if body.priority is not None:
                r["reference"]["priority"] = body.priority or None
            if body.asset is not None:
                r["reference"]["asset"] = body.asset or None
            if body.reviewed:
                r.pop("review", None)
            if body.stale:
                check(not r["locked"], f"Unlock {key} first.")
                r["facts"] = [f for f in r["facts"] if not f.get("stale")]
            return key
        return self.change(body, "edit", f"Edit {key}", mutate)

    def evidence(self, kind, key, project):
        r = find(self.read(project), key)
        check(r and r["kind"] == kind, "Unknown record.")
        return dict(id=key, name=r["name"], values=values(r), facts=r["facts"])

    def state(self, project, end: int, timeline: str = "main"):
        return state_at(self.read(project), end, timeline)


def install_production(app, analysis, body):
    engine = Production(analysis.jobs, analysis)

    @app.post("/api/analysis/compare")
    async def compare(request: Request):
        return await run_in_threadpool(engine.compare, await body(request))

    @app.post("/api/analysis/{key}/commit")
    def commit(key: str, revision: int):
        return engine.commit(key, revision)

    @app.get("/api/analysis/{key}/results")
    def results(key: str):
        return analysis.result(key)

    @app.get("/api/analysis/{key}/conflicts")
    def conflicts(key: str):
        return analysis.result(key)["conflicts"]

    @app.get("/api/entities")
    def records(project: str):
        return engine.read(project)

    @app.put("/api/entities")
    async def restore(project: str, request: Request):
        return await run_in_threadpool(engine.restore, project, await body(request))

    @app.post("/api/entities/merge")
    async def merge(request: Request):
        return await run_in_threadpool(engine.merge, await body(request))

    @app.post("/api/entities/split")
    async def split(request: Request):
        return await run_in_threadpool(engine.split, await body(request))

    @app.post("/api/entities/{kind}")
    async def create(kind: str, request: Request):
        return await run_in_threadpool(engine.create, kind, await body(request))

    @app.patch("/api/entities/{kind}/{key}")
    async def patch(kind: str, key: str, request: Request):
        return await run_in_threadpool(engine.patch, kind, key, await body(request))

    @app.get("/api/entities/{kind}/{key}/evidence")
    def evidence(kind: str, key: str, project: str):
        return engine.evidence(kind, key, project)

    @app.get("/api/continuity/state")
    def state(project: str, end: int, timeline: str = "main"):
        return engine.state(project, end, timeline)
