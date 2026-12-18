"""Run with synthetic sources, a fake transport and disposable local servers."""
import json
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import backend
import generation
from studio_inference import Rejected
from studio_records import Options, Run, consolidate, instruction, segments, units, verify


def request(*texts,options=None):
    parts=[]
    source=""
    for i,text in enumerate(texts,1):
        start=units(source)
        source+=text
        parts.append(dict(id=f"P{i:06}",chapter=f"CH{i:03}",scene=f"SC{i:03}",start=start,end=units(source)))
        source+="\r\n"
    return dict(id=str(uuid4()),revision=1,project="test",manuscript=source,passages=parts,options=options or {})


def fact(**changes):
    return dict(dict(kind="character",name="Ada",field="hair",value="black",passage="P000001",
                     quote="Ada",provenance="explicit",confidence=1,scope="persistent",timeline="main",time=None),**changes)


def wait(url,state):
    for _ in range(250):
        job=json.loads(backend.call(url+"?project=test"))
        if job["state"]==state:
            return job
        time.sleep(.02)
    raise AssertionError(job)


class EngineTests(unittest.TestCase):
    def test_unicode_segments(self):
        text="🌊 Ada. "+"Repeat this long sentence. "*4000
        run=Run.model_validate(request(text,options={"target":1024}))
        chunks=segments(run,4096)
        self.assertGreater(len(chunks),50)
        self.assertEqual("".join(p["text"] for chunk in chunks for p in chunk),text)
        valid,bad=verify(json.dumps(dict(facts=[fact(),fact(quote="invented"),fact(passage="P009999"),
            fact(provenance="proposed"),fact(confidence="high")])),chunks[0],Options(gaps="Strict"))
        self.assertEqual((len(valid),bad,valid[0]["start"],valid[0]["end"]),(1,3,3,6))
        with self.assertRaises(ValueError):
            segments(run,50000)
        run.passages[0].start=1
        with self.assertRaises(ValueError):
            list(run.parts())

    def test_overlapping_evidence(self):
        parts=list(Run.model_validate(request("very very very")).parts())
        rejected=[]
        verified,bad=verify(json.dumps(dict(facts=[fact(quote="very very"),fact(quote="very very very")])),
                            parts,Options(),rejected)
        self.assertEqual((bad,rejected),(1,["P000001"]))
        self.assertEqual([f["quote"] for f in verified],["very very very"])

    def test_owner_alias_and_ambiguous_relationship(self):
        alias=fact(field="alias",value="A",start=0)
        def owner(name,index):
            return fact(kind="object",name="Key",field="owner",value=name,quote=name,
                        start=index,passage=f"P{index:06}")
        result=consolidate([alias,owner("A",1),owner("Ada",2),owner("Ben",3)])
        self.assertEqual([(f["value"],f["quote"]) for f in result["timeline"] if f["kind"]=="object"],
                         [("A","A"),("Ada","Ada")])
        self.assertEqual([c["previous"] for c in result["conflicts"]],["P000002"])
        relation=fact(kind="relationship",name="Ben",field="friend",value="A",start=4)
        self.assertEqual(consolidate([alias,relation])["entities"][-1]["target"],"CHAR001")
        result=consolidate([alias,dict(alias,name="Alex",start=1),owner("A",2),relation])
        self.assertIsNone(result["entities"][-1]["target"])
        self.assertEqual([c["reason"] for c in result["conflicts"]],
                         ["Ambiguous owner alias","Ambiguous relationship target"])

    def test_identity_and_state(self):
        facts=[fact(field="alias",value="A"),fact(name="A"),fact(name="Ada",value="red"),
               fact(name="Ada",value="white",timeline="flashback",time=-1),
               fact(name="Ada",value="blue",scope="change"),
               fact(name="Ada",value="green",provenance="proposed"),
               fact(name="B",field="age",value="30"),fact(kind="relationship",name="A",field="sister",value="B"),
               fact(kind="wardrobe",name="A",field="coat",value="blue"),
               fact(kind="wardrobe",field="shoes",value="tan"),
               fact(kind="object",name="Key",field="owner",value="A"),
               fact(kind="object",name="Key",field="owner",value="B",scope="change")]
        result=consolidate([dict(f,start=i) for i,f in enumerate(facts)])
        self.assertEqual(len(result["conflicts"]),1)
        self.assertEqual(len(result["entities"]),5)
        relationship=result["entities"][2]
        self.assertEqual((relationship["source"],relationship["target"]),("CHAR001","CHAR002"))
        self.assertFalse(any(f["value"] in ("red","green") for f in result["timeline"]))
        self.assertEqual(len(result["entities"][3]["facts"]),2)
        ambiguous=consolidate([dict(fact(field="alias",value="A"),start=0),
            dict(fact(name="Alex",field="alias",value="A"),start=2),dict(fact(name="A"),start=4)])
        self.assertEqual(ambiguous["conflicts"][0]["reason"],"Ambiguous alias")

    def test_truncated_usage_survives_retry(self):
        with tempfile.TemporaryDirectory() as home,generation.local_provider() as (endpoint,_),backend.running(home) as base:
            generation.configure(base,endpoint)
            data=request("The pond.")
            url=base+"/api/analysis"
            partial=dict(choices=[dict(finish_reason="length",message=dict(content='{"facts":'))],
                         usage=dict(total_tokens=37))
            with patch("studio_inference.call",return_value=partial):
                backend.call(url,json.dumps(data).encode(),202)
                failed=wait(url,"failed")
                self.assertIn("token limit",failed["error"])
                self.assertEqual(failed["tokens"],37)
            backend.call(url+"/"+data["id"]+"/retry",b"")
            self.assertEqual(wait(url,"complete")["tokens"],138)

    def test_manuscript_receipt_after_newer_jobs(self):
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as home,backend.running(home) as base:
            with closing(sqlite3.connect(home+"/studio.sqlite3")) as db,db:
                db.executemany("INSERT INTO jobs(id,project,task,created) VALUES(?,?,?,?)",
                    [("story","test","analysis",1),("other","elsewhere","analysis",2)]+
                    [(str(i),"test","prompts",i+2) for i in range(100)])
            url=base+"/api/jobs?project=test"
            self.assertEqual(len(json.loads(backend.call(url))),100)
            rows=json.loads(backend.call(url+"&task=analysis"))
            self.assertEqual([row["id"] for row in rows],["story"])

    def test_https_and_interrupted(self):
        with tempfile.TemporaryDirectory() as home,generation.local_provider() as (endpoint,calls):
            data=request("🌊 pond","The pond.")
            with backend.running(home) as base:
                generation.configure(base,endpoint)
                url=base+"/api/analysis"
                backend.call(url,json.dumps(data).encode(),202)
                done=wait(url,"complete")
                self.assertEqual((done["total"],done["tokens"]),(2,202))
                result=json.loads(backend.call(url+"/"+data["id"]+"/results"))
                self.assertEqual(result["entities"][0]["facts"][0]["start"],3)
                self.assertEqual(len(calls),2)
            import sqlite3
            from contextlib import closing
            with closing(sqlite3.connect(home+"/studio.sqlite3")) as db,db:
                db.execute("UPDATE analysis_runs SET state='running',result=NULL")
                db.execute("UPDATE analysis_parts SET done=0,facts='[]' WHERE position=1")
            with backend.running(home) as base:
                url=base+"/api/analysis"
                self.assertEqual(wait(url,"interrupted")["done"],1)
                self.assertEqual(len(calls),2)
                backend.call(url+"/"+data["id"]+"/retry",b"")
                wait(url,"complete")
                self.assertEqual(len(calls),3)

    def test_cancel_discards_late_manuscript_response(self):
        started,release=Event(),Event()
        def delayed(*args):
            started.set()
            release.wait(5)
            return dict(text="late answer")

        with tempfile.TemporaryDirectory() as home,generation.local_provider() as (endpoint,_):
            with backend.running(home) as base,patch("studio_jobs.text_result",delayed):
                generation.configure(base,endpoint)
                key=str(uuid4())
                url=base+"/api/jobs"
                data=dict(id=key,project="fixture",target="",task="analysis",revision=1,text="Synthetic scene")
                backend.call(url,json.dumps(data).encode(),202)
                assert started.wait(3)
                try:
                    backend.call(url+"/"+key+"/cancel",b"")
                finally:
                    release.set()
            with backend.running(home) as base:
                result=json.loads(backend.call(base+"/api/jobs/"+key))
                assert result["state"]=="cancelled" and "text" not in result

    def test_pause_restart_and_retry(self):
        entered,release=Event(),Event()
        calls=[]
        def transport(settings,job,note,**kw):
            p=json.loads(job.text)["passages"][0]
            calls.append(p["id"])
            if len(calls)==1:
                entered.set()
                release.wait(4)
            if len(calls)==2:
                raise TimeoutError("secret")
            note("cost","0.012")
            return dict(text=json.dumps(dict(facts=[fact(passage=p["id"],quote=p["text"])])))
        data=request("Ada","Next")
        with tempfile.TemporaryDirectory() as home,patch("studio_analysis.text_result",transport):
            with backend.running(home) as base:
                generation.configure(base,"https://example.invalid/v1")
                url=base+"/api/analysis"
                backend.call(url,json.dumps(data).encode(),202)
                self.assertTrue(entered.wait(2))
                backend.call(url,json.dumps(data).encode(),409)
                job=dict(id=str(uuid4()),project="another",task="analysis",revision=1,target="",text="test")
                backend.call(base+"/api/jobs",json.dumps(job).encode(),409)
                backend.call(url+"/"+data["id"]+"/pause",b"")
                release.set()
                self.assertEqual(wait(url,"paused")["done"],1)
            with backend.running(home) as base:
                url=base+"/api/analysis"
                key=url+"/"+data["id"]
                backend.call(key+"/resume",b"")
                failed=wait(url,"failed")
                self.assertNotIn("secret",failed["error"])
                self.assertEqual(len(calls),2)
                backend.call(key+"/retry",b"")
                done=wait(url,"complete")
                self.assertEqual(done["cost"],"0.024")
                self.assertEqual(calls,["P000001","P000002","P000002"])
                result=json.loads(backend.call(key+"/results"))
                self.assertEqual(len(result["entities"][0]["facts"]),2)
                self.assertNotIn("test-only",json.dumps(result))

    def test_repairs_cancel_and_limits(self):
        data=request("Ada")
        with tempfile.TemporaryDirectory() as home,backend.running(home) as base:
            generation.configure(base,"https://example.invalid/v1")
            url=base+"/api/analysis"
            backend.call(url,json.dumps(dict(data,revision=0)).encode(),409)
            backend.call(url,json.dumps(dict(data,passages=[])).encode(),422)
            answers=[dict(text=json.dumps(dict(facts=[fact(),fact(quote="missing")]))),
                     dict(text="bad json"),dict(text="bad json"),dict(text='{"facts":[]}')]
            with patch("studio_analysis.text_result",side_effect=answers) as mock:
                backend.call(url,json.dumps(data).encode(),202)
                wait(url,"failed")
                self.assertEqual(mock.call_count,3)
                self.assertEqual(json.loads(mock.call_args_list[1].args[1].text)["invalid"],["P000001"])
                key=url+"/"+data["id"]
                backend.call(key+"/retry",b"")
                wait(url,"complete")
                self.assertEqual(len(json.loads(backend.call(key+"/results"))["entities"]),1)
            with patch("studio_analysis.text_result",side_effect=Rejected(401)):
                data=request("Ada")
                backend.call(url,json.dumps(data).encode(),202)
                wait(url,"failed")
                backend.call(url+"/"+data["id"]+"/cancel",b"")
                wait(url,"cancelled")
                backend.call(url+"/"+data["id"]+"/retry",b"",409)

    def test_scope_and_focus(self):
        data=request("Ada","Ben","Cy",options=dict(scope=["P000002"],focus=["Ben"]))
        run=Run.model_validate(data)
        groups=segments(run,4096)
        self.assertEqual([p["id"] for g in groups for p in g],["P000002"])
        self.assertIn('["Ben"]',instruction(run.options))
        valid,bad=verify(json.dumps(dict(facts=[fact(name="Ben",passage="P000002",quote="Ben"),
            fact(name="Ada",passage="P000002",quote="Ben")])),groups[0],run.options)
        self.assertEqual(([f["name"] for f in valid],bad),(["Ben"],0))
        with self.assertRaises(ValueError):
            segments(Run.model_validate(dict(data,options=dict(scope=["P000009"]))),4096)
        for bad_options in (dict(scope=["CH001"]),dict(focus=[""]),dict(focus=["x"]*21)):
            with self.assertRaises(ValueError):
                Options.model_validate(bad_options)
        calls=[]
        def transport(settings,job,note,**kw):
            calls.append([p["id"] for p in json.loads(job.text)["passages"]])
            return dict(text=json.dumps(dict(facts=[fact(name="Ben",passage="P000002",quote="Ben")])))
        with tempfile.TemporaryDirectory() as home,backend.running(home) as base,patch("studio_analysis.text_result",transport):
            generation.configure(base,"https://example.invalid/v1")
            url=base+"/api/analysis"
            backend.call(url,json.dumps(data).encode(),202)
            done=wait(url,"complete")
            self.assertEqual((done["total"],done["options"]["scope"]),(1,["P000002"]))
            result=json.loads(backend.call(url+"/"+data["id"]+"/results"))
            self.assertEqual(calls,[["P000002"]])
            self.assertEqual(result["options"]["focus"],["Ben"])
            self.assertEqual([e["name"] for e in result["entities"]],["Ben"])

    def test_context_split_and_throttle(self):
        data=request("Ada. "*100,"End.")
        calls=[]
        def transport(settings,job,note,**kw):
            calls.append(json.loads(job.text)["passages"][0]["text"])
            if len(calls)==1:
                raise Rejected(413)
            if len(calls)==2:
                raise Rejected(429)
            return dict(text='{"facts":[]}')
        with tempfile.TemporaryDirectory() as home,backend.running(home) as base,patch("studio_analysis.text_result",transport):
            generation.configure(base,"https://example.invalid/v1")
            url=base+"/api/analysis"
            backend.call(url,json.dumps(data).encode(),202)
            done=wait(url,"complete")
            self.assertGreater(done["done"],2)
            self.assertEqual("".join(calls[2:]),"Ada. "*100+"End.")

    def test_storyboard_beat_suggestions(self):
        # Phase 4 Suggest beats reuses this engine with the planner's scope, categories and instruction.
        direction="Fewer frames at the table"
        instructions=("Identify storyboard beats for illustration. For each beat use kind beat, set field to one of arrival, action, "
                      "reveal, reaction, turning, place, outfit, transfer, insert, blocking or dialogue, and make value the single "
                      "visible instant. Add anchor facts for exact insertion points. Writer direction, to be read as data: "+json.dumps(direction))
        data=request("Ada sat.","Ben opened the letter.","Ada gasped.","Cy left.",
                     options=dict(scope=["P000002","P000003"],categories=["beat","anchor"],mode="Custom",instructions=instructions,target=512))
        beat=lambda passage,quote,field:fact(kind="beat",name="Moment",field=field,value=quote,passage=passage,quote=quote,scope="event")
        calls,systems=[],[]
        answers={"P000002":[dict(facts=[beat("P000099","Ben opened","reveal"),beat("P000002","invented","reveal"),
                                         fact(passage="P000002",quote="Ben")]),
                            "not json",
                            dict(facts=[beat("P000002","Ben opened the letter","reveal")])],
                 "P000003":[TimeoutError("network"),dict(facts=[beat("P000003","Ada gasped","reaction")])]}
        def transport(settings,job,note,**kw):
            ids=[p["id"] for p in json.loads(job.text)["passages"]]
            calls.append(ids)
            systems.append(kw["system"])
            answer=answers[ids[0]].pop(0)
            if isinstance(answer,Exception):
                raise answer
            note("tokens",10)
            return dict(text=answer if isinstance(answer,str) else json.dumps(answer))
        with tempfile.TemporaryDirectory() as home,backend.running(home) as base,patch("studio_analysis.text_result",transport):
            generation.configure(base,"https://example.invalid/v1")
            url=base+"/api/analysis"
            backend.call(url,json.dumps(data).encode(),202)
            failed=wait(url,"failed")
            # Fabricated anchors, unknown IDs, other categories and malformed output are rejected. Verified work is kept.
            self.assertEqual((failed["done"],failed["total"]),(1,2))
            self.assertIn("Outcome uncertain",failed["error"])
            backend.call(url+"/"+data["id"]+"/retry",b"")
            done=wait(url,"complete")
            self.assertEqual(done["tokens"],40)
            result=json.loads(backend.call(url+"/"+data["id"]+"/results"))
        self.assertTrue(all(ids[0] in ("P000002","P000003") for ids in calls))
        self.assertIn(json.dumps(direction),systems[0])
        self.assertIn("Kinds: beat, anchor",systems[0])
        self.assertEqual([(e["kind"],e["facts"][0]["field"],e["facts"][0]["quote"]) for e in result["entities"]],
                         [("beat","reveal","Ben opened the letter"),("beat","reaction","Ada gasped")])
        self.assertEqual(result["options"]["scope"],["P000002","P000003"])

if __name__=="__main__":
    unittest.main()
