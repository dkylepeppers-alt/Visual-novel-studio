"""Exercise the real Pi loop and loopback server with synthetic data and no provider traffic."""
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
from uuid import uuid4

import backend
from backend import call
import disk
from studio_assistant import evidence, source_map
from studio_assistant_context import reference_evidence


def reply(edits=()):
    return dict(answer="Checked F002", edits=list(edits))


def edit(field="prompt", after="A blue door", target="F002"):
    return dict(id=target, field=field, after=after, reason="Matches the passage")


def mock(value):
    return dict(text=json.dumps(value), cost="0.01")


def check():
    source = source_map("🌙\r\nleft 🌄 door right\rnext")
    frame = dict(id="F", inputs=[], source_lines=[2, 2], sourceStart=12, sourceEnd=16)
    assert evidence(frame, source)["passage"] == "door"
    assert evidence(dict(frame, source_lines=[3, 3], sourceStart=23, sourceEnd=27), source)["passage"] == "next"
    # Saved corrections replace the ongoing value. Stale facts drop out and temporary looks keep their own value.
    fixture = disk.project()
    ada = fixture["production"]["records"][0]
    ada["edits"] = {"Coat": "brown", "eyes": "grey"}
    ada["facts"] += [disk.fact("coat", "torn", "P000002", "CH001", 30, scope="temporary"),
                     disk.fact("hair", "short", "P000002", "CH001", 30, stale=True)]
    facts = reference_evidence(fixture["assets"][0], fixture)["facts"]
    values = [(f["field"], f["value"]) for f in facts]
    assert ("coat", "brown") in values and ("coat", "red") not in values and ("coat", "torn") in values
    assert ("eyes", "grey") in values and ("hair", "short") not in values
    with tempfile.TemporaryDirectory() as home, backend.running(home) as base, patch("studio_inference.text_result") as model:
        api = base + "/api/projects"
        saved, _ = disk.save(api, disk.project(), disk.blobs())
        project = api + "/" + saved["id"]
        url = project + "/assistant"
        thread = str(uuid4())

        def ask(mode, value, status=200, revision=1, ids=None):
            run = str(uuid4())
            data = dict(run=run, thread=thread, mode=mode, message="Check the door", ids=ids or ["F002"],
                        revision=revision, settings=0, fields=["prompt", "lighting"] if mode=="Agent" else [])
            model.side_effect = [mock(v) for v in value]
            call(url, json.dumps(data).encode(), status)
            return url + "/" + run

        before = call(project)
        invalid = dict(run=str(uuid4()), thread=thread, mode="Ask", message="Check rules",
                       ids=["F002"], revision=1, settings=0, skill="0"*64)
        call(url, json.dumps(invalid).encode(), 409)
        assert not model.called
        ask("Ask", [dict(inspect=["F002"]), reply()])
        assert model.call_count == 2
        assert "F001" not in model.call_args.args[1].text
        ask("Ask", [reply([edit()])], 422)
        ask("Review", [dict(inspect=["F001"])], 422)
        ask("Review", [reply([edit(target="F001")])], 422)
        ask("Agent", [reply([edit(target="F001")])], ids=["F001"])
        assert "Checked F002" not in model.call_args.args[1].text
        assert json.loads(call(url))[0]["edits"][0]["blocked"] == "Approved"
        ask("Agent", [reply([edit("notes", "unauthorized")])], 422)
        def stop_during_call(*args, **kwargs):
            run = json.loads(call(url))[0]["run"]
            call(url + "/" + run + "/stop", b"")
            return mock(reply([edit()]))
        model.side_effect = stop_during_call
        payload = dict(run=str(uuid4()), thread=thread, mode="Agent", fields=["prompt"],
                       ids=["F002"], revision=1, settings=0, message="Change prompt")
        call(url, json.dumps(payload).encode(), 409)
        stopped = json.loads(call(url))[0]
        assert stopped["state"] == "Stopped" and stopped["usage"][0]["cost"] == "0.01"
        preview = ask("Review", [reply([edit(), edit("notes", "skip this")])])
        stale = ask("Review", [reply([edit()])])
        assert call(project) == before
        selected = b'{"revision":1,"indices":[0]}'
        call(preview + "/apply", selected)
        call(stale + "/apply", selected, 409)
        after = json.loads(call(project))
        assert after["frames"][1]["prompt"] == "A blue door" and not after["frames"][1]["notes"]
        assert after["frames"][0] == json.loads(before)["frames"][0]
        agent = ask("Agent", [reply([edit("lighting", "sunrise")])], revision=2)
        call(preview + "/undo?revision=3", b"")
        frame = json.loads(call(project))["frames"][1]
        assert frame["prompt"] == "" and frame["brief"]["lighting"] == "sunrise"
        call(agent + "/undo?revision=4", b"")
        path = Path(home) / "projects" / saved["id"] / "scenes/F002/prompt.md"
        path.write_text("editor draft")
        ask("Agent", [reply([edit()])], 409, revision=5)
        assert path.read_text() == "editor draft"
        call(url + "/threads/" + thread, method="DELETE")
        assert json.loads(call(url)) == []
        print("PASS Pi tools, scopes, approvals, partial apply, stale previews, Agent, undo, external edits and deletion")


def visual():
    with tempfile.TemporaryDirectory() as home, backend.running(home) as base, patch("studio_inference.call") as provider:
        api = base + "/api/projects"
        saved, _ = disk.save(api, disk.project(), disk.blobs())
        project = api + "/" + saved["id"]
        url = project + "/assistant"
        caps = json.loads(call(url+"/capabilities"))
        assert not caps["vision"] and "outline" in caps["guides"]
        data = dict(run=str(uuid4()), thread=str(uuid4()), mode="Ask", ids=[], refs=["R1"],
                    images=[dict(task="references", id="R1", version="master", digest=disk.sha(disk.A))],
                    revision=1, settings=0, message="Check this reference")
        call(url, json.dumps(data).encode(), 422)
        endpoint = base+"/api/settings"
        defaults = json.loads(call(endpoint))["defaults"]
        defaults["assistant"]["model"] = "gpt-4o"
        call(endpoint, json.dumps(dict(revision=0, defaults=defaults, keys={}, endpoints={"custom_text":"","custom_image":""})).encode(), method="PUT")
        data.update(settings=1)
        call(url, json.dumps(dict(data, refs=["R2"])).encode(), 422)
        assert not provider.called
        def answer(value):
            return dict(choices=[dict(message=dict(content=json.dumps(value)))], usage=dict(total_tokens=12))
        provider.side_effect = [answer(dict(answer="Private visual detail")), answer(reply()),
                                answer(reply([edit("referencePrompt", "Portrait", "R1")]))]
        call(url, json.dumps(data).encode())
        content = provider.call_args.args[3]["messages"][-1]["content"]
        assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")
        assert "data:image" not in call(url).decode()
        data.update(run=str(uuid4()), images=[], refs=["R2"])
        call(url, json.dumps(data).encode())
        text = provider.call_args.args[3]["messages"][-1]["content"]
        assert isinstance(text, str) and "Private visual detail" not in text and "Ada face" not in text
        data.update(run=str(uuid4()), refs=["R1"], mode="Agent", fields=["referencePrompt"])
        call(url, json.dumps(data).encode())
        asset = json.loads(call(project))["assets"][0]
        assert asset["prompt"]["text"] == "Portrait" and asset["sha256"] == disk.sha(disk.A)
        assert json.loads(call(url))[0]["usage"][0]["tokens"] == 12
        # A continuation after inspect still carries the checked picture.
        provider.reset_mock()
        provider.side_effect = [answer(dict(inspect=["F002"])), answer(reply())]
        data.update(run=str(uuid4()), mode="Ask", fields=[], ids=["F002"], refs=["R1"], revision=2,
                    images=[dict(task="references", id="R1", version="master", digest=disk.sha(disk.A))])
        call(url, json.dumps(data).encode())
        assert provider.call_count == 2
        for sent in provider.call_args_list:
            content = sent.args[3]["messages"][-1]["content"]
            assert isinstance(content, list) and content[1]["image_url"]["url"].startswith("data:image/png;base64,")
        print("PASS scoped visual transfer, inspection continuations, reference editing and context isolation")


def generation():
    from batches import until
    import studio_inference
    with tempfile.TemporaryDirectory() as home, backend.running(home) as base, patch("studio_inference.text_result") as model, \
            patch("studio_jobs.image_result") as render:
        api = base + "/api/projects"
        fixture = disk.project()
        fixture["frames"][0]["locked"] = True
        fixture["frames"][1]["prompt"] = "Before"
        saved, _ = disk.save(api, fixture, disk.blobs())
        project = api + "/" + saved["id"]
        url = project + "/assistant"
        model.return_value = mock(reply())
        render.return_value = dict(image=studio_inference.image_data(disk.E), cost="0.02")
        data = dict(run=str(uuid4()), thread=str(uuid4()), mode="Ask", ids=["F001","F002"], browser=fixture["key"],
                    revision=1, settings=0, message="Check continuity and render alternates",
                    renders=[dict(task="scenes", id=k) for k in ("F001","F002")])
        send = lambda status=200: call(url, json.dumps(data).encode(), status)
        send(422)
        assert not model.called
        data.update(mode="Review")
        send()
        assert not render.called
        submit = url+"/"+data["run"]+"/submit"
        payload = b'{"revision":1,"indices":[1]}'
        call(submit, payload)
        call(submit, payload, 409)
        until(lambda: json.loads(call(url))[0]["jobs"][0]["state"]=="complete")
        assert render.call_count == 1
        data.update(mode="Agent", run=str(uuid4()), fields=["prompt"])
        model.return_value = mock(reply([edit(), edit(target="F001")]))
        send()
        until(lambda: json.loads(call(url))[0]["jobs"][0]["state"]=="complete")
        assert render.call_count == 2 and render.call_args.args[1].text=="A blue door"
        turn = json.loads(call(url))[0]
        assert turn["renders"][0]["blocked"] and turn["jobs"][0]["target"]=="F002"
        assert json.loads(call(project))["frames"][0] == fixture["frames"][0]
        send(409)
        assert render.call_count == 2
        print("PASS explicit Review and Agent batches, locked targets, committed inputs and idempotence")


def storyboard():
    with tempfile.TemporaryDirectory() as home, backend.running(home) as base, patch("studio_inference.text_result") as model:
        api = base + "/api/projects"
        fixture = disk.project()
        fixture["queue"] = []
        fixture["storyboard"]["version"] = 1
        text = "Ada looks up. Bea nods.\nThe door opens."
        fixture["manuscript"] = text
        fixture.pop("production")
        fixture["structure"].update(sha256=disk.sha(text.encode()), passages=[
            dict(id="P1", chapter="CH001", scene="SC001", start=0, end=23, first=1, last=1),
            dict(id="P2", chapter="CH001", scene="SC001", start=24, end=len(text), first=2, last=2)])
        fixture["frames"] = [dict(fixture["frames"][1], id="F00"+str(i), source_lines=[i,i]) for i in (1,2)]
        fixture["assets"][0].update(selected="v1", decisions=[dict(action="approve", asset="R1", version="v1", digest=disk.sha(disk.A))])
        fixture["frames"][0]["inputs"] = [dict(slot=1, asset="R1", role="Identity", digest=disk.sha(disk.B))]
        saved, _ = disk.save(api, fixture, disk.blobs())
        project = api + "/" + saved["id"]
        url = project + "/assistant"
        revision = 1
        for field, value in [("move","0"),("split","0"),("insert","0"),("merge","F002"),("remove","retire"),("repair","resolve")]:
            run = str(uuid4())
            model.return_value = mock(reply([edit(field,value,"F002" if field=="remove" else "F001")]))
            data = dict(run=run, thread=str(uuid4()), mode="Agent", fields=[field], revision=revision,
                        settings=0, ids=["F001","F002"], refs=["R1"], message="Change storyboard")
            call(url, json.dumps(data).encode())
            turn = json.loads(call(url))[0]
            assert turn["state"] == "applied", turn
            after = json.loads(call(project))
            assert after["manuscript"] == text and after["frames"] != fixture["frames"]
            assert len(after["frames"]) == {"split":3,"insert":3,"remove":1,"merge":1}.get(field,2)
            call(url+"/"+run+"/undo?revision="+str(revision+1), b"")
            restored = json.loads(call(project))
            assert restored["frames"] == fixture["frames"] and restored["storyboard"] == fixture["storyboard"]
            revision += 2
        model.return_value = mock(reply([edit("merge","F002","F001")]))
        data.update(run=str(uuid4()), revision=revision, fields=["merge"], ids=["F001"])
        call(url, json.dumps(data).encode(), 422)
        model.return_value = mock(reply([edit("insert","999","F001")]))
        data.update(run=str(uuid4()), fields=["insert"])
        call(url, json.dumps(data).encode())
        assert json.loads(call(url))[0]["edits"][0]["blocked"]
        assert json.loads(call(project))["frames"] == fixture["frames"]
        print("PASS storyboard placements, merge scope, retire, binding repair and atomic undo")


def capacity():
    """Assistant turns take a shared generation slot before any provider call."""
    import sqlite3
    from contextlib import closing
    from types import SimpleNamespace
    from fastapi import HTTPException
    from studio_jobs import Jobs
    one = SimpleNamespace(defaults=SimpleNamespace(concurrency=1))

    def full():
        with closing(sqlite3.connect(Path(home) / "studio.sqlite3")) as db:
            try:
                Jobs.capacity(db, one)
            except HTTPException as exc:
                return exc.status_code == 409
            return False

    with tempfile.TemporaryDirectory() as home, backend.running(home) as base, patch("studio_inference.text_result") as model:
        api = base + "/api/projects"
        saved, _ = disk.save(api, disk.project(), disk.blobs())
        url = api + "/" + saved["id"] + "/assistant"
        data = dict(run=str(uuid4()), thread=str(uuid4()), mode="Ask", message="Check the door", ids=["F002"],
                    revision=1, settings=0)
        with closing(sqlite3.connect(Path(home) / "studio.sqlite3")) as db, db:
            db.execute("INSERT INTO jobs(id,project,target,task,state) VALUES('busy','elsewhere','X','scenes','running')")
        call(url, json.dumps(data).encode(), 409)
        assert not model.called
        with closing(sqlite3.connect(Path(home) / "studio.sqlite3")) as db, db:
            db.execute("UPDATE jobs SET state='failed' WHERE id='busy'")
        held = []
        model.side_effect = lambda *args, **kwargs: held.append(full()) or mock(reply())
        call(url, json.dumps(dict(data, run=str(uuid4()))).encode())
        assert held == [True] and not full()
        print("PASS Assistant turns share generation capacity")


def boundaries():
    """Merges across segment boundaries, retired frames with saved takes and undo of repair with a prompt."""
    import sqlite3
    from fastapi import HTTPException
    import studio_assistant_board as board
    # A complete job counts as registered when the frame held its take before the edit, even once retired.
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE project_keys(project TEXT, key TEXT)")
        db.execute("CREATE TABLE jobs(id TEXT, project TEXT, target TEXT, task TEXT, state TEXT)")
        db.execute("INSERT INTO project_keys VALUES('disk','browser')")
        db.execute("INSERT INTO jobs VALUES('job-retired','browser','F013','scenes','complete')")
        before = {"F013": dict(id="F013", takes=[dict(version="v1", job="job-retired")])}
        board.check_jobs(db, "disk", ["F013"], before, {})
        try:
            board.check_jobs(db, "disk", ["F013"], {}, {})
        except HTTPException as exc:
            assert exc.status_code == 409
        else:
            raise AssertionError("Unregistered job accepted")
    with tempfile.TemporaryDirectory() as home, backend.running(home) as base, patch("studio_inference.text_result") as model:
        api = base + "/api/projects"
        fixture = disk.project()
        fixture["queue"] = []
        fixture["storyboard"]["version"] = 1
        lines = [f"Line {i} of the scene." for i in range(1, 14)]
        text = "\n".join(lines)
        fixture["manuscript"] = text
        fixture.pop("production")
        starts = [text.index(line) for line in lines]
        fixture["structure"].update(sha256=disk.sha(text.encode()), passages=[
            dict(id=f"P{i}", chapter="CH001", scene="SC001", start=at, end=at+len(lines[i-1]), first=i, last=i)
            for i, at in enumerate(starts, 1)])
        fixture["frames"] = [dict(fixture["frames"][1], id=f"F{i:03}", source_lines=[i, i]) for i in range(1, 14)]
        fixture["assets"][0].update(selected="v1", decisions=[dict(action="approve", asset="R1", version="v1", digest=disk.sha(disk.A))])
        fixture["frames"][0]["inputs"] = [dict(slot=1, asset="R1", role="Identity", digest=disk.sha(disk.B))]
        saved, _ = disk.save(api, fixture, disk.blobs())
        project = api + "/" + saved["id"]
        url = project + "/assistant"
        ids = [f["id"] for f in fixture["frames"]]
        run = str(uuid4())
        model.side_effect = [mock(reply([edit("merge", "F013", "F012")])), mock(reply())]
        data = dict(run=run, thread=str(uuid4()), mode="Agent", fields=["merge"], revision=1, settings=0,
                    ids=ids, message="Merge the last two frames")
        call(url, json.dumps(data).encode())
        turn = json.loads(call(url))[0]
        assert turn["segments"] == 2 and turn["state"] == "applied", turn
        assert [f["id"] for f in json.loads(call(project))["frames"]] == ids[:12]
        call(url + "/" + run + "/undo?revision=2", b"")
        assert json.loads(call(project))["frames"] == fixture["frames"]
        run = str(uuid4())
        model.side_effect = None
        model.return_value = mock(reply([edit("repair", "resolve", "F001"), edit("prompt", "@image1 Ada looks up", "F001")]))
        data.update(run=run, fields=["repair", "prompt"], ids=["F001"], refs=["R1"], revision=3, message="Repair and rewrite")
        call(url, json.dumps(data).encode())
        assert json.loads(call(url))[0]["state"] == "applied"
        changed = json.loads(call(project))["frames"][0]
        assert changed["prompt"] == "@image1 Ada looks up" and changed["inputs"] != fixture["frames"][0]["inputs"]
        call(url + "/" + run + "/undo?revision=4", b"")
        assert json.loads(call(project))["frames"] == fixture["frames"]
        print("PASS cross-segment merge, retired-frame job audit and undo of repair with prompt")


def recovery():
    from batches import until
    import studio_assistant
    import studio_inference
    import sqlite3

    def lost(settings, job, note):
        note("submitted", True)
        raise TimeoutError()

    with tempfile.TemporaryDirectory() as home, patch("studio_inference.text_result") as model, \
            patch("studio_jobs.image_result", side_effect=lost) as render:
        model.return_value = mock(reply())
        with backend.running(home) as base:
            api = base+"/api/projects"
            fixture = disk.project()
            fixture["frames"][1]["prompt"] = "Open door"
            saved, _ = disk.save(api, fixture, disk.blobs())
            path = "/api/projects/"+saved["id"]+"/assistant"
            data = dict(run=str(uuid4()), thread=str(uuid4()), mode="Agent", settings=0, browser=fixture["key"],
                        ids=["F002"], renders=[dict(task="scenes",id="F002")], revision=1, message="Generate door")
            call(base+path, json.dumps(data).encode())
            until(lambda:json.loads(call(base+path))[0]["jobs"][0]["state"]=="unknown")
            assert render.call_count == 1
        with backend.running(home) as base:
            url = base+path
            assert json.loads(call(url))[0]["jobs"][0]["state"]=="unknown"
            call(url,json.dumps(data).encode(),409)
            call(url,json.dumps(dict(data,run=str(uuid4()))).encode())
            assert "Reconcile" in json.loads(call(url))[0]["skipped"][0]["reason"]
            assert render.call_count == 1
            call(url+"/threads/"+data["thread"],method="DELETE")
            call(url,json.dumps(data).encode(),409)
            assert not json.loads(call(url))
            with patch.object(studio_assistant, "ROOT", Path(home)):
                call(url,json.dumps(dict(data,run=str(uuid4()),mode="Ask",renders=[])).encode(),503)
            assert render.call_count == 1
            fixture["frames"] = [dict(fixture["frames"][1],id="X"+str(i)) for i in range(13)]
            fixture["key"] = "different-browser"
            fixture["queue"] = []
            other, _ = disk.save(base+"/api/projects", fixture, disk.blobs())
            other_url = base+"/api/projects/"+other["id"]+"/assistant"
            assert json.loads(call(other_url)) == []
            request = dict(data,mode="Ask",ids=[f["id"] for f in fixture["frames"]],renders=[],run=str(uuid4()))
            model.reset_mock()
            model.side_effect = [mock(dict(answer="First checkpoint")),mock(dict(answer="Second checkpoint"))]
            call(other_url,json.dumps(request).encode())
            record = json.loads(call(other_url))[0]
            assert record["segments"] == model.call_count == len(record["usage"]) == 2
            assert "First checkpoint" in model.call_args.args[1].text and "F002" not in model.call_args.args[1].text
            assert "0.01" == record["usage"][1]["cost"]
            bad = dict(request,run=str(uuid4()),ids=["X1"])
            model.side_effect = [mock(dict(inspect=["X1"],shell="ignored"))]
            call(other_url,json.dumps(bad).encode(),422)
            call(other_url,json.dumps(dict(bad,run=str(uuid4()),guides={"untrusted":"project"})).encode(),409)
            assert model.call_count==3
            with sqlite3.connect(Path(home)/"studio.sqlite3") as db:
                assert db.execute("SELECT count(*) FROM jobs").fetchone()[0]==1
        print("PASS lost submission, restart, chat deletion, missing Pi, scoped segments and malformed tools")


def chapters():
    """Three selected chapters, one locked, one current master, one approved image input."""
    from batches import until
    from studio_inference import image_data
    for mode in ("Ask", "Review", "Agent"):
        with tempfile.TemporaryDirectory() as home, backend.running(home) as base, \
                patch("studio_inference.text_result") as model, patch("studio_jobs.image_result") as render:
            api = base+"/api/projects"
            fixture = disk.project()
            lines = ["Outside selection", "Do not transmit", "The red coat.", "Locked frame.", "She turns."]
            text = "\n".join(lines)
            fixture.update(manuscript=text, queue=[])
            fixture.pop("production")
            starts = [text.index(line) for line in lines]
            fixture["structure"].update(sha256=disk.sha(text.encode()),
                chapters=[dict(id=f"C{i}", first=f"P{i}", title=str(i)) for i in range(1,6)],
                passages=[dict(id=f"P{i}", first=i,last=i,start=at,end=at+len(lines[i-1]),
                               chapter=f"C{i}",scene=f"S{i}") for i,at in enumerate(starts,1)])
            fixture["frames"] = [dict(fixture["frames"][1],id=f"F{i}",source_lines=[i,i],prompt="Old") for i in range(1,6)]
            fixture["frames"][2].update(master=disk.image(disk.C), takes=[dict(version="v1",image=disk.image(disk.C))], selected="v1")
            fixture["frames"][3].update(locked=True,decisions=[dict(action="approve",version="v1")])
            fixture["frames"][4]["inputs"] = [dict(asset="R1", role="Identity",slot=1,digest=disk.sha(disk.A))]
            fixture["assets"][0].update(selected="v1",decisions=[dict(action="approve",asset="R1",version="v1",digest=disk.sha(disk.A))])
            saved, _ = disk.save(api, fixture, disk.blobs())
            project = api+"/"+saved["id"]
            url = project+"/assistant"
            cfg = base+"/api/settings"
            defaults = json.loads(call(cfg))["defaults"]
            defaults["assistant"]["model"] = "gpt-4o"
            call(cfg,json.dumps(dict(revision=0,defaults=defaults,keys={},endpoints={"custom_text":"","custom_image":""})).encode(),method="PUT")
            ids = ["F3","F4","F5"]
            data = dict(mode=mode, run=str(uuid4()),thread=str(uuid4()),browser=fixture["key"],revision=1,settings=1,
                        message="Check coat continuity in chapters 3–5 and prepare corrections and alternate takes",
                        ids=ids,images=[dict(task="scenes",id="F3",version="v1",digest=disk.sha(disk.C))],
                        fields=["prompt"] if mode=="Agent" else [],
                        renders=[] if mode=="Ask" else [dict(task="scenes",id=k) for k in ids])
            edits = [edit("prompt",v,k) for k,v in zip(ids,["Red coat","Skipped","@image1 turns in a red coat"])]
            model.return_value = mock(reply([] if mode=="Ask" else edits))
            render.return_value = dict(image=image_data(disk.E),cost="0.02")
            before = call(project)
            call(url,json.dumps(data).encode())
            sent = model.call_args.args[1]
            assert "The red coat" in sent.text and "Do not transmit" not in sent.text and sent.images==[image_data(disk.C)]
            if mode!="Agent":
                assert call(project)==before and not render.called
            if mode=="Ask":
                continue
            run = url+"/"+data["run"]
            if mode=="Review":
                call(run+"/submit",b'{"revision":1,"indices":[0]}',409)
                call(run+"/apply",b'{"revision":1,"indices":[0,2]}')
                assert not render.called
                call(run+"/submit",b'{"revision":2,"indices":[0,2]}')
            until(lambda:len([j for j in json.loads(call(url))[0].get("jobs",[]) if j["state"]=="complete"])==2)
            assert [x.args[1].target for x in render.call_args_list]==["F3","F5"]
            assert render.call_args_list[1].args[1].references[0].digest==disk.sha(disk.A)
            after = json.loads(call(project))
            assert after["frames"][:2]==fixture["frames"][:2] and after["frames"][3]==fixture["frames"][3]
            assert after["frames"][2]["master"]==disk.image(disk.C) and after["assets"]==fixture["assets"]
            assert after["manuscript"]==text and after["frames"][4]["prompt"]==edits[2]["after"]
            after["frames"][2]["prompt"]="Later writer edit"
            disk.save(api,after,disk.blobs(),saved["id"],2)
            call(run+"/undo?revision=3",b"",409)
            assert json.loads(call(project))["frames"][2]["prompt"]=="Later writer edit"
    print("PASS visual chapter audit in Ask, Review and Agent with protected records and undo conflict")


def browser():
    from playwright.sync_api import sync_playwright, expect
    with tempfile.TemporaryDirectory() as home, backend.running(home) as base, patch("studio_inference.text_result") as model, sync_playwright() as pw:
        chrome = pw.chromium.launch()
        page = chrome.new_context(viewport={"width": 360, "height": 800}).new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.set_default_timeout(6000)
        page.goto(base + "/#studio=" + backend.TOKEN)

        def click(name):
            page.get_by_role("button", name=name, exact=True).first.click()

        def more(name):
            click(name)

        click("Try demo")
        click("Assistant")
        expect(page.locator("#firstSave")).to_be_visible()
        click("Check continuity")
        expect(page.locator("#chatText")).to_have_value("Check continuity")
        page.set_viewport_size({"width":1080,"height":800})
        click("Collapse Assistant")
        click("Expand Assistant")
        expect(page.locator("#chatText")).to_have_value("Check continuity")
        page.set_viewport_size({"width":360,"height":800})
        click("Assistant")
        expect(page.locator("#chatText")).to_have_value("Check continuity")
        assert not model.called and not json.loads(backend.call(base+"/api/projects"))
        model.return_value = mock(reply())
        click("Send")
        expect(page.locator("#chatLog")).to_contain_text("Checked F002")
        assert model.call_count==1 and len(json.loads(backend.call(base+"/api/projects")))==1
        expect(page.locator("#firstSave")).to_be_hidden()
        model.reset_mock()
        more("Settings")
        expect(page.locator("[data-act=diskSave]")).to_have_text("Save revision")
        # Ask Assistant keeps unsaved scene edits unless the writer discards them.
        click("Storyboard")
        click("Editor")
        page.locator("#prompt").fill("Unsaved scene edit")
        page.once("dialog", lambda dialog: dialog.dismiss())
        click("Ask Assistant")
        expect(page.locator("#prompt")).to_have_value("Unsaved scene edit")
        expect(page.locator("#assistant")).to_have_count(0)
        page.once("dialog", lambda dialog: dialog.accept())
        click("Ask Assistant")
        expect(page.locator("#assistant")).to_have_count(1)
        # A long turn runs outside the action queue. Navigation proceeds while the reply is pending.
        import threading
        gate = threading.Event()
        model.side_effect = lambda *args, **kwargs: gate.wait(10) and mock(reply())
        page.locator("#chatText").fill("Slow check")
        click("Send")
        expect(page.locator("#chatStatus")).to_contain_text("Working")
        more("Queue")
        expect(page.get_by_role("heading", name="Planned frames")).to_be_visible()
        gate.set()
        more("Assistant")
        expect(page.locator("#chatLog article")).to_have_count(2)
        expect(page.locator("#chatLog article").last).to_contain_text("Checked F002")
        model.side_effect = None
        model.reset_mock()
        assert page.evaluate("""async () => {
          const {chapterFrames}=await import('/assistant.js')
          const structure={chapters:[{id:'A',first:'one'},{id:'B',first:'two'}],
            passages:[{id:'one',first:1},{id:'two',first:4}]}
          const frames=[[1,3],[3,4],[4,6]].map(source_lines=>({source_lines}))
          return chapterFrames({structure,frames},['B'])
        }""") == [False, False, True]
        click("Check production locally")
        expect(page.locator("#chatChecks")).to_contain_text("Missing master")
        expect(page.locator("#chatChecks")).not_to_contain_text("F02")
        assert not model.called
        assert page.evaluate("""async () => {
          const {diagnostics}=await import('/assistant.js')
          const frames=[{id:'F01',inputs:[{asset:'A'}]}]
          const jobs=['A','B'].map(target=>({task:'references',target,state:'unknown',id:'job'}))
          return diagnostics(frames,jobs,()=>[])[0].jobs
        }""") == ["references · A · unknown · job"]
        page.locator("#chatMode").select_option("Review")
        page.locator("#chatSkill").check()
        page.locator("#chatText").fill("Revise this prompt")
        model.return_value = mock(reply([edit(target="F01")]))
        click("Send")
        card = page.locator("#chatLog article").last
        try:
            expect(card).to_contain_text("A blue door")
            expect(card).to_contain_text("Illustrator v")
            assert "binding_order" in model.call_args.args[1].text
            for width in (320, 360, 390, 412, 1080):
                page.set_viewport_size({"width": width, "height": 800})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
            card.locator("[data-accept]").check()
            click("Apply selected")
            expect(card).to_contain_text("Undo edits")
            click("Undo edits")
            expect(card).to_contain_text("undone")
            page.locator("#chatMode").select_option("Agent")
            page.locator('[data-field][value=notes]').check()
            page.locator("#chatText").fill("Update notes")
            model.return_value = mock(reply([edit("notes", "<b>note</b>", "F01")]))
            click("Send")
            expect(card).to_contain_text("<b>note</b>")
            expect(card).to_contain_text("Undo edits")
            assert "binding_order" not in model.call_args.args[1].text
            # A second tab holds the same review. A later save in the first tab invalidates it.
            second = page.context.new_page()
            second.goto(base + "/#studio=" + backend.TOKEN)
            second.get_by_role("button", name="Open story", exact=True).first.click()
            second.get_by_role("button", name="Assistant", exact=True).click()
            expect(second.locator("#chatLog")).to_contain_text("<b>note</b>")
            page.locator("#chatMode").select_option("Review")
            page.locator("#chatText").fill("Update notes again")
            model.return_value = mock(reply([edit("notes", "Second edit", "F01")]))
            click("Send")
            expect(card).to_contain_text("Second edit")
            second.get_by_role("button", name="Refresh", exact=True).click()
            other = second.locator("#chatLog article").last
            other.locator("[data-accept]").check()
            card.locator("[data-accept]").check()
            click("Apply selected")
            expect(card).to_contain_text("Undo edits")
            other.get_by_role("button", name="Apply selected").click()
            expect(second.locator("output")).to_contain_text("another tab")
            second.close()
            # Interrupt the local copy after disk commit and recover without replay.
            page.locator("#chatMode").select_option("Agent")
            page.locator('[data-field][value=notes]').check()
            page.locator("#chatText").fill("Interrupted save")
            model.return_value = mock(reply([edit("notes","Interrupted edit","F01")]))
            page.evaluate("""() => {
              const original=IDBObjectStore.prototype.put
              IDBObjectStore.prototype.put=function(...args){
                if(this.name==='projects'){IDBObjectStore.prototype.put=original;throw Error('Synthetic failure')}
                return original.apply(this,args)
              }
            }""")
            click("Send")
            expect(page.locator("#chatRecovery")).to_contain_text("Reopen published copy")
            calls = model.call_count
            click("Reopen published copy")
            expect(page.locator("h1")).to_have_text("Storyboard")
            more("Assistant")
            expect(page.locator("#chatLog")).to_contain_text("Interrupted edit")
            assert model.call_count == calls
            # The recovered copy must own a saved disk revision before starting jobs.
            more("Settings")
            click("Save revision")
            expect(page.locator("output")).to_contain_text("Saved to disk")
            more("Assistant")
            page.locator("#chatMode").select_option("Review")
            page.get_by_text("References", exact=True).first.click()
            page.locator("[data-reference]").first.check()
            page.locator("#chatRenders summary").click()
            page.locator("[data-render]").first.check()
            page.locator("#chatText").fill("Prepare a new headland reference and alternate")
            model.return_value = mock(reply([edit("referencePrompt","Headland at night","Coast")]))
            with patch("studio_jobs.image_result") as render:
                from studio_inference import image_data
                render.return_value = dict(image=image_data(disk.A),cost="0.04")
                click("Send")
                expect(card).to_contain_text("Headland at night")
                assert not render.called
                click("Select eligible")
                click("Apply selected")
                card.locator("[data-submit]").check()
                click("Submit batch")
                expect(card).to_contain_text("complete", timeout=10000)
                assert render.call_count == 1 and render.call_args.args[1].text == "Headland at night"
                expect(card).to_contain_text("$0.05")
                for width in (320,360,390,412,1080):
                    page.set_viewport_size({"width":width,"height":800})
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
            # Phase 11A. The panel has its own brand-first picker for the Assistant profile.
            page.set_viewport_size({"width":360,"height":800})
            groups = page.locator("#chatProvider optgroup").evaluate_all("g=>g.map(x=>x.label)")
            assert groups[:3] == ["Claude", "ChatGPT", "Grok"], groups
            assert page.locator("#chatProvider option").count() == 9
            page.locator("#chatProvider").select_option("anthropic")
            expect(page.locator("#chatPick")).to_contain_text("not connected")
            expect(page.locator("#chatProfileSave")).to_be_disabled()
            click("Connect Claude · API key…")
            expect(page.get_by_role("heading", name="Settings", exact=True)).to_be_visible()
            expect(page.locator("details.connection[open] [name=anthropic_key]")).to_be_visible()
            # A failed catalog can be retried, and changing the endpoint invalidates it.
            page.locator("#conn-Customendpoint summary").first.click()
            page.fill("[name=custom_text_base]", "https://one.example/v1")
            click("Save settings")
            expect(page.locator(".prefFooter [role=status]")).to_have_text("Settings saved")
            requests = []
            def catalog(route):
                requests.append(route.request.url)
                if len(requests) == 1:
                    route.fulfill(status=503, json={"detail":"Fixture outage"})
                else:
                    route.fulfill(json={"models":["first" if len(requests)==2 else "second"]})
            page.route("**/api/settings/custom_text/models?*", catalog)
            more("Assistant")
            provider = page.locator("#chatProvider")
            provider.select_option("custom_text")
            expect(page.locator("#chatPick")).to_contain_text("Model list unavailable")
            provider.select_option("nano")
            provider.select_option("custom_text")
            expect(page.locator("#chatModels option")).to_have_attribute("value","first")
            page.fill("#chatModel","   ")
            expect(page.locator("#chatProfileSave")).to_be_disabled()
            more("Settings")
            page.locator("#conn-Customendpoint summary").first.click()
            page.fill("[name=custom_text_base]", "https://two.example/v1")
            click("Save settings")
            expect(page.locator(".prefFooter [role=status]")).to_have_text("Settings saved")
            with patch("studio_settings.shutil.which", return_value="/usr/bin/claude"), \
                 patch("studio_settings.check_account", return_value=dict(provider="claude", models=["sonnet", "opus"], note="Fixture")):
                more("Assistant")
                provider.select_option("custom_text")
                expect(page.locator("#chatModels option")).to_have_attribute("value","second")
                assert len(requests)==3
                page.fill("#chatModel","gpt-4o")
                click("Use this model")
                expect(page.locator("#chatCapability")).to_contain_text("Vision available")
                page.fill("#chatText","Keep this draft")
                page.select_option("#chatMode","Agent")
                page.locator("[data-field]").first.check()
                click("Whole project")
                scope = page.locator("[data-scope]:checked").count()
                assert scope > 1
                page.locator("[data-picture]:enabled").first.evaluate("el=>el.click()")
                expect(page.locator("[data-picture]:checked")).to_have_count(1)
                provider.select_option("claude")
                expect(page.locator("#chatProfileSave")).to_be_enabled()
                expect(page.locator("#chatModels option")).to_have_count(2)
                page.locator("#chatModel").fill("sonnet")
                expect(page.locator("#chatPick")).to_contain_text("subscription CLIs do not accept images")
                click("Use this model")
                expect(page.locator("#chatProvider")).to_have_value("claude")
                expect(page.locator("#chatCapability")).to_contain_text("subscription CLIs do not accept images")
                expect(page.locator("#chatProfileSave")).to_be_disabled()
            expect(page.locator("#chatText")).to_have_value("Keep this draft")
            expect(page.locator("#chatMode")).to_have_value("Agent")
            expect(page.locator("[data-field]").first).to_be_checked()
            expect(page.locator("[data-scope]:checked")).to_have_count(scope)
            expect(page.locator("[data-picture]:checked")).to_have_count(0)
            expect(page.locator("#chatDestination")).to_contain_text("Subscription CLIs")
            saved = json.loads(backend.call(base + "/api/settings"))["defaults"]["assistant"]
            assert (saved["provider"], saved["model"]) == ("claude", "sonnet"), saved
            assert page.locator("[data-picture]:enabled").count() == 0
            assert not errors, errors
        except Exception:
            print(page.locator("main").inner_text()[-800:], page.locator("output").inner_text(), errors)
            raise
        chrome.close()
        print("PASS Assistant phone layouts, preview, linked save, undo and Agent")


if __name__ == "__main__":
    check()
    visual()
    generation()
    storyboard()
    capacity()
    boundaries()
    recovery()
    chapters()
    browser()
