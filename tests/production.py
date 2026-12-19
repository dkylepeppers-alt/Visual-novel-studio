"""Phase 3C production routes with a synthetic manuscript, a fake transport and a disposable server."""
import json
from copy import deepcopy
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import backend
import generation
from studio_records import units

TEXT = ["Ada wore a red coat.", "Bea held the brass key.", "Ada gave the brass key to Bea."]


def source(texts):
    parts, manuscript = [], ""
    for i, text in enumerate(texts, 1):
        start = units(manuscript)
        manuscript += text
        parts.append(dict(id=f"P{i:06}", chapter=f"CH{i:03}", scene=f"SC{i:03}", start=start, end=units(manuscript)))
        manuscript += "\n\n"
    return dict(manuscript=manuscript, passages=parts)


def fact(kind, name, field, value, passage, quote, scope="persistent"):
    return dict(kind=kind, name=name, field=field, value=value, passage=passage, quote=quote, provenance="explicit",
                confidence=1, scope=scope, timeline="main", time=None)


FACTS = {"P000001": [fact("character", "Ada", "coat", "red", "P000001", "red coat")],
         "P000002": [fact("character", "Bea", "pose", "holding", "P000002", "Bea held"),
                     fact("object", "Key", "owner", "Bea", "P000002", "Bea held")],
         "P000003": [fact("object", "Key", "owner", "Ada", "P000003", "Ada gave"),
                     fact("event", "Handover", "event", "Ada gives the key", "P000003", "gave the brass", "event")]}


def transport(settings, job, note, **kw):
    sent = json.loads(job.text)["passages"]
    return dict(text=json.dumps(dict(facts=[f for p in sent for f in FACTS.get(p["id"], []) if f["quote"] in p["text"]])))


class ProductionRoutes(unittest.TestCase):
    def test_review_revision_and_commit_checks(self):
        with tempfile.TemporaryDirectory() as home, backend.running(home) as base, \
                patch("studio_analysis.text_result", transport):
            generation.configure(base, "https://example.invalid/v1")
            api = base + "/api/"

            def call(path, data=None, status=200, method=None):
                raw = backend.call(api + path, None if data is None else json.dumps(data).encode(), status, method=method)
                return json.loads(raw) if raw else None

            def run(src, **options):
                key = str(uuid4())
                call("analysis/start", dict(id=key, project="novel", revision=1, options=options, **src), 202)
                for _ in range(250):
                    status = call("analysis/" + key)
                    if status["state"] == "complete":
                        return key
                    time.sleep(.02)
                raise AssertionError(status)

            def commit(body, status=200):
                preview = call("analysis/compare", dict(project="novel", **body))
                return preview, call(f"analysis/{preview['id']}/commit?revision={preview['base']}", None, status, "POST")

            first = run(source(TEXT))
            self.assertEqual(call(f"analysis/{first}/conflicts")[0]["reason"], "Unexplained change")
            self.assertEqual(len(call(f"analysis/{first}/results")["entities"]), 4)
            draft = call(f"analysis/{first}/results")
            picked = [draft["entities"][0]["id"]]
            call("analysis/compare", dict(project="novel", revision=0, run=first, selected=["unknown"]), 422)
            call("analysis/compare", dict(project="novel", revision=0, run=first, selected=picked,
                                          fingerprint="outdated"), 409)
            subset = call("analysis/compare", dict(project="novel", revision=0, run=first, selected=picked))
            self.assertEqual(subset["preview"]["records"]["added"], ["CHAR001"])
            self.assertEqual(call("entities?project=novel")["records"], [])
            preview, done = commit(dict(revision=0, run=first))
            self.assertEqual(preview["preview"]["records"]["added"], ["CHAR001", "CHAR002", "OBJ001", "EVT001"])
            ws = done["production"]
            self.assertEqual((ws["revision"], ws["issues"][0]["id"]), (1, "CONFLICT001"))
            # A preview is single use and tied to the revision it was computed from.
            call(f"analysis/{preview['id']}/commit?revision=0", status=409, method="POST")
            stale = call("analysis/compare", dict(project="novel", revision=1, run=first))
            call("entities/character/CHAR002", dict(project="novel", revision=1, status="approved"), method="PATCH")
            call(f"analysis/{stale['id']}/commit?revision=1", status=409, method="POST")
            call("entities/character/CHAR002", dict(project="novel", revision=1, status="rejected"), 409, "PATCH")

            # Edit, lock and approve.
            edit = dict(project="novel", revision=2, fields=dict(coat="green", eyes="grey"), locks=["coat"], status="approved")
            ws = call("entities/character/CHAR001", edit, method="PATCH")["production"]
            ada = ws["records"][0]
            self.assertEqual((ada["edits"], ada["locks"], ada["status"]), ({"coat": "green", "eyes": "grey"}, ["coat"], "approved"))
            call("entities/character/CHAR001", dict(project="novel", revision=3, fields=dict(coat="blue")), 422, "PATCH")
            call("entities/location/CHAR001", dict(project="novel", revision=3, status="approved"), 422, "PATCH")

            # Undo a mistaken merge through entities/split.
            before = json.dumps(call("entities?project=novel")["records"])
            ws = call("entities/merge", dict(project="novel", revision=3, ids=["CHAR001", "CHAR002"]), method="POST")["production"]
            self.assertEqual(ws["records"][1]["status"], "merged")
            self.assertIn("Bea", ws["records"][0]["aliases"])
            call("entities/character/CHAR002", dict(project="novel", revision=4, name="B"), 422, "PATCH")
            call("entities/merge", dict(project="novel", revision=4, ids=["CHAR001", "OBJ001"]), 422, "POST")
            ws = call("entities/split", dict(project="novel", revision=4, id="CHAR001", merged="CHAR002"), method="POST")["production"]
            self.assertEqual(json.dumps(ws["records"]), before)

            # Resolve the ownership conflict, then read state and evidence.
            call("entities/conflict/CONFLICT001", dict(project="novel", revision=5, resolution="change"), method="PATCH")
            state = call(f"continuity/state?project=novel&end={source(TEXT)['passages'][2]['end']}")
            self.assertEqual({(s["name"], s["field"]): s["value"] for s in state}[("Key", "owner")], "Ada")
            self.assertEqual({(s["name"], s["field"]): s["value"] for s in state}[("Ada", "coat")], "green")
            evidence = call("entities/object/OBJ001/evidence?project=novel")
            self.assertEqual([f["quote"] for f in evidence["facts"]], ["Bea held", "Ada gave"])
            made = call("entities/location", dict(project="novel", revision=6, name="Harbor", fields=dict(light="dusk")), method="POST")
            self.assertEqual(made["result"], "LOC001")

            # Split a record, then revise passage two. Unchanged citations move; changed ones go stale.
            ws = call("entities/split", dict(project="novel", revision=7, id="OBJ001", facts=[0], name="Brass key"), method="POST")["production"]
            self.assertEqual(ws["records"][-1]["id"], "OBJ002")
            revised = ["Morning.", TEXT[0], "Bea dropped the brass key.", TEXT[2]]
            after = source(revised)
            for p, old_id in zip(after["passages"], ["P000004", "P000001", "P000005", "P000003"]):
                p["id"] = old_id
            preview, done = commit(dict(revision=8, before=source(TEXT), after=after))
            self.assertEqual([x["record"] for x in preview["preview"]["stale"]], ["CHAR002", "OBJ002"])
            self.assertEqual(preview["preview"]["changed_passages"], ["P000004", "P000005"])
            ws = done["production"]
            moved = ws["records"][0]["facts"][0]
            self.assertEqual(after["manuscript"][moved["start"]:moved["end"]], "red coat")

            # Reanalyze only the changed passages: locks, manual values, approvals and other evidence stay.
            FACTS["P000005"] = [fact("character", "Bea", "pose", "dropping", "P000005", "Bea dropped"),
                                fact("character", "Ada", "coat", "silver", "P000005", "brass key")]
            scoped = run(after, scope=ws["changed"], categories=["character"])
            preview, done = commit(dict(revision=9, run=scoped))
            self.assertEqual([x["value"] for x in preview["preview"]["added"]], ["dropping"])
            ws = done["production"]
            ada = ws["records"][0]
            self.assertEqual((ada["status"], ada["edits"]["coat"]), ("approved", "green"))
            self.assertNotIn("silver", [f["value"] for f in ada["facts"]])
            self.assertEqual(ws["changed"], [])
            ws = call("entities/character/CHAR002", dict(project="novel", revision=10, stale="remove", reviewed=True),
                      method="PATCH")["production"]
            self.assertTrue(all(not f.get("stale") for f in ws["records"][1]["facts"]))
            self.assertEqual([h["revision"] for h in ws["history"]], list(range(1, 12)))

            # A restored copy seeds the server once. Invalid records are refused.
            call("entities?project=copy", ws, method="PUT")
            call("entities?project=copy", ws, 409, "PUT")
            broken = dict(ws, records=ws["records"] + ws["records"][:1])
            call("entities?project=other", broken, 422, "PUT")
            self.assertEqual(call("entities?project=copy")["revision"], 11)
            self.assertEqual(call("entities?project=none")["records"], [])

    def test_review_findings(self):
        saved = deepcopy(FACTS)
        self.addCleanup(lambda: (FACTS.clear(), FACTS.update(saved)))
        with tempfile.TemporaryDirectory() as home, backend.running(home) as base, \
                patch("studio_analysis.text_result", transport):
            generation.configure(base, "https://example.invalid/v1")
            api = base + "/api/"

            def call(path, data=None, status=200, method=None):
                raw = backend.call(api + path, None if data is None else json.dumps(data).encode(), status, method=method)
                return json.loads(raw) if raw else None

            def run(project, src, facts, **options):
                FACTS.clear()
                FACTS.update(facts)
                key = str(uuid4())
                call("analysis/start", dict(id=key, project=project, revision=1, options=options, **src), 202)
                for _ in range(250):
                    if call("analysis/" + key)["state"] == "complete":
                        return key
                    time.sleep(.02)
                raise AssertionError(key)

            def commit(project, **body):
                ws = call("entities?project=" + project)
                preview = call("analysis/compare", dict(project=project, revision=ws["revision"], **body))
                return call(f"analysis/{preview['id']}/commit?revision={preview['base']}", None, 200, "POST")["production"]

            def state(project, end):
                return {(x["name"], x["field"]): x["value"] for x in call(f"continuity/state?project={project}&end={end}")}

            def u16(text, start, end):
                return text.encode("utf-16-le")[2 * start:2 * end].decode("utf-16-le")

            # Explicit aliases join the committed identity, so a scoped run over an alias-only passage reuses it.
            src = source(["Robert, called Bob, stood.", "Bob smiled."])
            commit("alias", run=run("alias", src, {"P000001": [fact("character", "Robert", "alias", "Bob", "P000001", "called Bob"),
                                                               fact("character", "Robert", "pose", "standing", "P000001", "stood")]}))
            ws = commit("alias", run=run("alias", src, {"P000002": [fact("character", "Bob", "mood", "happy", "P000002", "Bob smiled")]},
                                         scope=["P000002"]))
            self.assertEqual([(r["id"], r["aliases"]) for r in ws["records"]], [("CHAR001", ["Bob"])])
            self.assertIn("happy", [f["value"] for f in ws["records"][0]["facts"]])

            # A partial run is checked against the evidence it did not reread.
            src = source(["Ada wore a red coat.", "The red coat was warm."])
            red = {"P000001": [fact("character", "Ada", "coat", "red", "P000001", "red coat")],
                   "P000002": [fact("character", "Ada", "coat", "red", "P000002", "red coat")]}
            commit("scoped", run=run("scoped", src, red))
            ws = commit("scoped", run=run("scoped", src, {"P000001": [fact("character", "Ada", "coat", "green", "P000001", "Ada wore")]},
                                          scope=["P000001"]))
            self.assertEqual([(i["reason"], i["passage"]) for i in ws["issues"]], [("Unexplained change", "P000002")])
            self.assertEqual(state("scoped", src["passages"][1]["end"])[("Ada", "coat")], "green")

            # A category-only run links wardrobe to the committed character.
            src = source(["Ada wore a red coat."])
            commit("links", run=run("links", src, {"P000001": [fact("character", "Ada", "hair", "black", "P000001", "Ada")]}))
            ws = commit("links", run=run("links", src, {"P000001": [fact("wardrobe", "Ada", "coat", "red", "P000001", "red coat")]},
                                         categories=["wardrobe"]))
            self.assertEqual([(r["id"], r["source"]) for r in ws["records"]], [("CHAR001", None), ("OUTFIT001", "CHAR001")])

            # Field locks hold against an accepted conflict, and a later decision restores the cited state.
            src = source(["Bea held the brass key.", "Ada gave the brass key to Bea."])
            ws = commit("resolve", run=run("resolve", src, {"P000001": [fact("object", "Key", "owner", "Bea", "P000001", "Bea held")],
                                                            "P000002": [fact("object", "Key", "owner", "Ada", "P000002", "Ada gave")]}))
            key = next(r for r in ws["records"] if r["name"] == "Key")
            end = src["passages"][1]["end"]
            self.assertEqual(state("resolve", end)[("Key", "owner")], "Bea")
            call(f"entities/object/{key['id']}", dict(project="resolve", revision=1, locks=["owner"]), method="PATCH")
            call("entities/conflict/CONFLICT001", dict(project="resolve", revision=2, resolution="change"), 422, "PATCH")
            call(f"entities/object/{key['id']}", dict(project="resolve", revision=2, locks=[]), method="PATCH")
            call("entities/conflict/CONFLICT001", dict(project="resolve", revision=3, resolution="change"), method="PATCH")
            self.assertEqual(state("resolve", end)[("Key", "owner")], "Ada")
            call("entities/conflict/CONFLICT001", dict(project="resolve", revision=4, resolution="keep"), method="PATCH")
            self.assertEqual(state("resolve", end)[("Key", "owner")], "Bea")

            # UTF-16 offsets survive a revision, and an undo after it restores the moved citations.
            texts = ["😀 Ada wore a red coat.", "😀 Bea held the brass key."]
            src = source(texts)
            commit("utf16", run=run("utf16", src, {"P000001": [fact("character", "Ada", "coat", "red", "P000001", "red coat")],
                                                   "P000002": [fact("character", "Bea", "pose", "holding", "P000002", "Bea held")]}))
            call("entities/merge", dict(project="utf16", revision=1, ids=["CHAR001", "CHAR002"]), method="POST")
            after = source(["Morning.", *texts])
            for p, old_id in zip(after["passages"], ["P000003", "P000001", "P000002"]):
                p["id"] = old_id
            ws = commit("utf16", before=src, after=after)
            self.assertFalse(any(f.get("stale") for r in ws["records"] for f in r["facts"]))
            ws = call("entities/split", dict(project="utf16", revision=3, id="CHAR001", merged="CHAR002"), method="POST")["production"]
            for r, quote in zip(ws["records"], ["red coat", "Bea held"]):
                self.assertEqual([u16(after["manuscript"], f["start"], f["end"]) for f in r["facts"]], [quote])

            # Restored records need every field later operations read.
            ws = call("entities?project=utf16")
            for drop in ("reference", "locked"):
                rec = {k: v for k, v in ws["records"][0].items() if k != drop}
                call("entities?project=broken-" + drop, dict(ws, records=[rec]), 422, "PUT")
            bad = dict(ws["records"][0], reference=dict(priority="urgent", asset=None))
            call("entities?project=broken-priority", dict(ws, records=[bad]), 422, "PUT")



if __name__ == "__main__":
    unittest.main()
