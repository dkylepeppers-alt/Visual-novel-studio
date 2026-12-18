"""Only writer-selected targets can produce jobs. Queue admission and run links commit together."""
import json
import subprocess
from contextlib import closing

from fastapi import HTTPException

import studio_assistant_context as context
import studio_external as external
from studio_batches import Batch, DiskLink
from studio_jobs import Job
from studio_inference import check_limits


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS assistant_batches(
        project TEXT, run TEXT, batch TEXT, jobs TEXT, PRIMARY KEY(project,run))""")


def activity(db, key, run):
    row = db.execute("SELECT batch,jobs FROM assistant_batches WHERE project=? AND run=?", (str(key), run)).fetchone()
    if not row:
        return {}
    jobs = []
    for jid in json.loads(row[1]):
        result = db.execute("SELECT id,task,target,state,remote,cost,error FROM jobs WHERE id=?", (jid,)).fetchone()
        if result:
            jobs.append(dict(zip(("id","task","target","state","remote","cost","error"), result)))
    return dict(batch=row[0], jobs=jobs)


def check_targets(turn, selected, refs, blocked, settings):
    result, seen = [], set()
    for target in turn.renders:
        pair = (target.task, target.id)
        scene = target.task == "scenes"
        item = (selected if scene else refs).get(target.id)
        if turn.mode == "Ask" or not item or pair in seen:
            raise HTTPException(422, "Choose distinct render targets within Review or Agent scope.")
        seen.add(pair)
        profile = getattr(settings.defaults, target.task)
        override = (item.get("render") or {}) if scene else {}
        result.append(dict(**target.model_dump(), blocked=blocked(item),
                           provider=override.get("provider") or profile.provider,
                           model=override.get("model") or profile.model,
                           inputs=[x.get("asset") or (x.get("previous") or {}).get("frame")
                                   for x in item["inputs"]] if scene else item.get("depends", [])))
    return result


def submit(store, scheduler, key, run, selection, node, blocked, agent=False):
    pair = (str(key), run)
    with store.lock(key), closing(store.connect()) as db:
        row = db.execute("SELECT state,content FROM assistant_runs WHERE project=? AND run=?", pair).fetchone()
        if not row or row[0] not in ("ready", "applied") or activity(db, key, run):
            raise HTTPException(409, "Run closed or already submitted. Check Queue.")
        record = json.loads(row[1])
        if record["mode"] != ("Agent" if agent else "Review") or record.get("cancelled"):
            raise HTTPException(409, "Render not authorized.")
        revision, raw = store.read(key)
        settings = scheduler.jobs.prefs.read()
        if (revision != record.get("published", record["revision"]) or revision != selection.revision
                or settings.revision != record["settings"] or external.review(store, key)["changes"]):
            raise HTTPException(409, "Disk, settings or external files changed. Request a fresh preview.")
        project = json.loads(raw)
        choices = record["renders"]
        if len(set(selection.indices)) != len(selection.indices) or any(i < 0 or i >= len(choices) for i in selection.indices):
            raise HTTPException(422, "Invalid batch selection.")
        targets = [choices[i] for i in selection.indices]
        if any(set(t["dependencies"]) - set(record.get("appliedIndices", [])) for t in targets):
            raise HTTPException(409, "Apply the required input changes first.")
        if any(t["blocked"] for t in targets):
            raise HTTPException(409, "Select eligible targets only.")
        public = settings.public()
        payload = dict(project=project, targets=targets, settings={k:public[k] for k in ("defaults","limits","revision")})
        try:
            rows = json.loads(subprocess.run(**node("queue.mjs"), input=json.dumps(payload).encode(),
                                             check=True, timeout=20).stdout)
        except (OSError, subprocess.SubprocessError, ValueError):
            raise HTTPException(422, "Cannot build batch. Check Node and the reference plan.") from None
        items, skipped, total = [], [], 0
        for entry in rows:
            scene = entry["task"] == "scenes"
            target = entry["id"]
            item = next((x for x in project["frames" if scene else "assets"] if x["id"] == target), None)
            try:
                if not item or blocked(item) or (scene and record["missing"] and item.get("master")):
                    raise HTTPException(409, "Protected or no longer eligible.")
                if entry.get("blocked"):
                    raise HTTPException(422, entry["blocked"])
                job = Job.model_validate(entry["job"])
                if db.execute("""SELECT 1 FROM jobs WHERE project IN (SELECT key FROM project_keys WHERE project=?)
                    AND task=? AND target=? AND state IN ('running','queued','paused','unknown','interrupted','recoverable')""",
                              (str(key), job.task, job.target)).fetchone():
                    raise HTTPException(409, "Unresolved job. Reconcile in Queue first.")
                for ref in job.references:
                    ref.data = context.raster(store, key, ref.digest).split(",",1)[1]
                check_limits(settings, job)
                scheduler.validate(job)
                total += len(job.model_dump_json().encode())
                if total > 128*1024*1024:
                    raise HTTPException(413, "Batch exceeds 128 MiB. Select fewer targets.")
                items.append(job)
            except (ValueError, OSError, HTTPException) as exc:
                skipped.append(dict(id=target, reason=getattr(exc, "detail", "Invalid inputs.")))

        def audit(tx, batch):
            record["skipped"] = skipped
            record["jobIds"] = [job.id for job in items]
            content = json.dumps(record)
            if not tx.execute("UPDATE assistant_runs SET content=? WHERE project=? AND run=? AND state=? AND content=?",
                              (content, *pair, row[0], row[1])).rowcount:
                raise HTTPException(409, "Run changed or stopped.")
            tx.execute("INSERT INTO assistant_batches VALUES(?,?,?,?)", (*pair, batch, json.dumps(record["jobIds"])))
            tx.execute("UPDATE assistant_history SET content=? WHERE project=? AND run=?", (content, *pair))

        if external.review(store, key)["changes"]:
            raise HTTPException(409, "Resolve external changes before queueing.")
        if not items:
            with scheduler.jobs.db() as tx:
                audit(tx, "skipped")
            return {"count": 0}
        batch = Batch(revision=project.get("rev", 0), items=items, disk=DiskLink(id=key, revision=revision))
        return scheduler.enqueue(batch, audit=audit)
