"""Private, resumable manuscript runs. One worker and one in-flight segment per run."""
from decimal import Decimal
import json
import time
from types import SimpleNamespace

from fastapi import BackgroundTasks, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from studio_accounts import COMMANDS
from studio_inference import Rejected, require, text_result
from studio_records import Run, Options, Response, consolidate, dump, instruction, segments, split_part, verify


def formats(provider,mode):
    if provider in COMMANDS or provider=="anthropic" or mode=="Prompt":
        return [None]
    schema={"type":"json_schema","json_schema":{"strict":True,"name":"records",
                                               "schema":Response.model_json_schema()}}
    obj={"type":"json_object"}
    if mode!="Auto":
        return [schema if mode=="Schema" else obj]
    return [schema,obj,None] if provider in ("openai","xai") else [None]


def divide(parts):
    if len(parts)>1:
        cut=len(parts)//2
        return [parts[:cut],parts[cut:]]
    size=len(dump(parts[0]["text"]).encode())
    if size<=256:
        return []
    return [[p] for p in split_part(parts[0],size//2)]


class Analysis:
    def __init__(self,jobs,stale):
        self.jobs,self.stale=jobs,stale
        with jobs.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS analysis_runs(
                id TEXT PRIMARY KEY, project TEXT, revision INTEGER, fingerprint TEXT, profile TEXT,
                options TEXT, state TEXT, error TEXT, cost TEXT, result TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS analysis_usage(
                run TEXT PRIMARY KEY, tokens INTEGER)""")
            db.execute("""CREATE TABLE IF NOT EXISTS analysis_parts(
                run TEXT, position INTEGER, source TEXT, facts TEXT, done INTEGER,
                PRIMARY KEY(run,position))""")
            db.execute("""UPDATE analysis_runs SET state='interrupted',
                error='Server stopped. Check provider records before retrying the unfinished segment.'
                WHERE state IN ('running','pausing')""")
            db.execute("UPDATE analysis_runs SET state='cancelled' WHERE state='cancelling'")

    def start(self,raw,background):
        settings=self.jobs.prefs.read()
        profile=settings.defaults.assistant
        try:
            run=Run.model_validate_json(raw)
            groups=segments(run,profile.tokens)
        except ValueError:
            raise HTTPException(422,"Check manuscript passages, limits and context size. Reserve space for output and instructions.") from None
        require(profile.model.strip() or profile.provider in COMMANDS,"Set an Assistant model in Settings.")
        with self.jobs.prefs.lock(),self.jobs.db() as db:
            if settings.revision!=run.revision or self.jobs.prefs.read().revision!=run.revision:
                raise HTTPException(409,self.stale)
            if db.execute("""SELECT 1 FROM analysis_runs WHERE id=? OR
                    (project=? AND state IN ('running','pausing','paused','cancelling','interrupted','failed'))""",
                    (run.id,run.project)).fetchone():
                raise HTTPException(409,"An analysis already exists. Refresh, resume or cancel it first.")
            self.jobs.capacity(db,settings)
            db.execute("INSERT INTO analysis_runs VALUES(?,?,?,?,?,?,'running',NULL,NULL,NULL)",
                       (run.id,run.project,run.revision,run.fingerprint(),profile.model_dump_json(),
                        run.options.model_dump_json()))
            db.executemany("INSERT INTO analysis_parts VALUES(?,?,?,'[]',0)",
                           ((run.id,i,dump(group)) for i,group in enumerate(groups)))
        background.add_task(self.work,run.id,settings)
        return {"id":run.id}

    def latest(self,project):
        with self.jobs.db() as db:
            row=db.execute("""SELECT id,state,error,profile,options,cost,fingerprint,revision,
                    (SELECT tokens FROM analysis_usage WHERE run=analysis_runs.id) AS tokens
                    FROM analysis_runs WHERE project=? ORDER BY rowid DESC LIMIT 1""",(project,)).fetchone()
            if not row:
                return None
            done,total=db.execute("SELECT SUM(done),COUNT(*) FROM analysis_parts WHERE run=?",(row["id"],)).fetchone()
        data=dict(row)
        for field in ("profile","options"):
            data[field]=json.loads(data[field])
        return dict(data,done=done,total=total)

    def status(self,key):
        with self.jobs.db() as db:
            row=db.execute("SELECT project FROM analysis_runs WHERE id=?",(key,)).fetchone()
        require(row,"Unknown analysis.")
        latest=self.latest(row["project"])
        require(latest and latest["id"]==key,"A newer analysis replaced this run.")
        return latest

    def result(self,key):
        with self.jobs.db() as db:
            row=db.execute("SELECT result FROM analysis_runs WHERE id=? AND state='complete'",(key,)).fetchone()
        require(row,"No completed draft.")
        return json.loads(row["result"])

    def control(self,key,action,background):
        settings=self.jobs.prefs.read()
        with self.jobs.db() as db:
            row=db.execute("SELECT * FROM analysis_runs WHERE id=?",(key,)).fetchone()
            require(row,"Unknown analysis.")
            state=row["state"]
            if action=="cancel" and state not in ("complete","cancelled"):
                new="cancelled"
            elif action=="pause" and state=="running":
                new="pausing"
            elif (action=="resume" and state=="paused") or (action=="retry" and state in ("interrupted","failed")):
                if settings.revision!=row["revision"]:
                    raise HTTPException(409,"Settings changed. Cancel this run and start a new analysis.")
                self.jobs.capacity(db,settings)
                new="running"
                background.add_task(self.work,key,settings)
            else:
                raise HTTPException(409,"Analysis state changed. Refresh to see available actions.")
            db.execute("UPDATE analysis_runs SET state=?,error=NULL WHERE id=?",(new,key))
        return {"state":new}

    def stop(self,key,error=None):
        with self.jobs.db() as db:
            state=db.execute("SELECT state FROM analysis_runs WHERE id=?",(key,)).fetchone()[0]
            if state=="cancelled":
                return True
            if state=="running" and not error:
                return False
            new="cancelled" if state=="cancelling" else "failed" if error else "paused"
            db.execute("UPDATE analysis_runs SET state=?,error=? WHERE id=?",(new,error,key))
            return True

    def report(self,key,field,value):
        if field=="tokens":
            with self.jobs.db() as db:
                db.execute("""INSERT INTO analysis_usage VALUES(?,?) ON CONFLICT(run)
                              DO UPDATE SET tokens=tokens+excluded.tokens""",(key,value))
        if field=="cost":
            with self.jobs.db() as db:
                previous=db.execute("SELECT cost FROM analysis_runs WHERE id=?",(key,)).fetchone()[0]
                db.execute("UPDATE analysis_runs SET cost=? WHERE id=?",
                           (format(Decimal(previous or "0")+Decimal(value),"f"),key))

    def work(self,key,settings):
        try:
            self.process(key,settings)
        except Exception as exc:
            message=exc.detail if isinstance(exc,HTTPException) else "Outcome uncertain. Check provider records before retrying."
            self.stop(key,message)

    def process(self,key,settings):
        with self.jobs.db() as db:
            row=db.execute("SELECT * FROM analysis_runs WHERE id=?",(key,)).fetchone()
        options=Options.model_validate_json(row["options"])
        profile=settings.defaults.assistant
        choices=formats(profile.provider,options.format)
        system=instruction(options)
        while not self.stop(key):
            with self.jobs.db() as db:
                part=db.execute("SELECT * FROM analysis_parts WHERE run=? AND done=0 ORDER BY position LIMIT 1",(key,)).fetchone()
                if not part:
                    break
                position=part["position"]
                previous=db.execute("SELECT source FROM analysis_parts WHERE run=? AND position=?",(key,position-1)).fetchone()
            source=json.loads(part["source"])
            prior=""
            if previous:
                # Limit overlap after escaping. It is never eligible for citations.
                prior="\n".join(p["text"] for p in json.loads(previous[0]))[-400:]
                while len(dump(prior).encode())>400:
                    prior=prior[len(prior)//4+1:]
            valid=json.loads(part["facts"])
            rejected=[]
            repair=0
            throttles=0
            while not self.stop(key):
                if self.jobs.prefs.read().revision!=settings.revision:
                    raise HTTPException(409,"Settings changed. Cancel this run and restart.")
                message=dict(context=prior,passages=source)
                if repair:
                    message["repair"]="Re-extract rejected facts using exact unique quotes. Return only corrections."
                    if rejected:
                        message["invalid"]=rejected
                        message["passages"]=[p for p in source if p["id"] in rejected]
                try:
                    response=text_result(settings,SimpleNamespace(task="analysis",text=dump(message)),
                                         lambda field,value:self.report(key,field,value),
                                         system=system,response_format=choices[0])
                except Rejected as exc:
                    if exc.unsupported and len(choices)>1:
                        choices.pop(0)
                        continue
                    if exc.status==429 and throttles<2:
                        throttles+=1
                        time.sleep(2**throttles)
                        continue
                    parts=divide(source) if exc.context and not valid else []
                    if not parts:
                        raise
                    with self.jobs.db() as db:
                        # Move later rows out of the way before inserting split segments.
                        db.execute("UPDATE analysis_parts SET position=-position WHERE run=? AND position>?",(key,position))
                        db.execute("UPDATE analysis_parts SET position=?-position WHERE run=? AND position<0",(len(parts)-1,key))
                        db.execute("DELETE FROM analysis_parts WHERE run=? AND position=?",(key,position))
                        db.executemany("INSERT INTO analysis_parts VALUES(?,?,?,'[]',0)",
                                       ((key,position+i,dump(group)) for i,group in enumerate(parts)))
                    break
                rejected=[]
                fresh,bad=verify(response["text"],message["passages"],options,rejected)
                existing={(f["kind"],f["name"],f["field"],f["value"],f["start"]) for f in valid}
                for f in fresh:
                    sig=(f["kind"],f["name"],f["field"],f["value"],f["start"])
                    if sig not in existing:
                        valid.append(f)
                        existing.add(sig)
                with self.jobs.db() as db:
                    db.execute("UPDATE analysis_parts SET facts=?,done=? WHERE run=? AND position=?",
                               (dump(valid),int(not bad),key,position))
                if not bad:
                    break
                repair+=1
                require(repair<=2,"Invalid structured output or evidence. Verified facts retained. Retry this segment.")
            else:
                return
        else:
            return
        with self.jobs.db() as db:
            facts=[f for part in db.execute("SELECT facts FROM analysis_parts WHERE run=? ORDER BY position",(key,))
                   for f in json.loads(part[0])]
        result=dict(version=1,run=key,fingerprint=row["fingerprint"],profile=profile.model_dump(),
                    options=options.model_dump(),**consolidate(facts))
        with self.jobs.db() as db:
            db.execute("""UPDATE analysis_runs SET result=?,state='complete' WHERE id=?
                       AND state IN ('running','pausing')""",(dump(result),key))
            db.execute("UPDATE analysis_runs SET state='cancelled' WHERE id=? AND state='cancelling'",(key,))


def install_analysis(app,jobs,body,stale):
    from studio_production import install_production
    engine=Analysis(jobs,stale)

    @app.post("/api/assistant/analyze",status_code=202)
    @app.post("/api/analysis",status_code=202)
    @app.post("/api/analysis/start",status_code=202)
    async def start(request: Request,background: BackgroundTasks):
        return await run_in_threadpool(engine.start,await body(request),background)

    # Production routes first: analysis/{id}/commit must not reach the run controls below.
    install_production(app,engine,body)
    app.get("/api/assistant/analysis-status")(engine.latest)
    app.get("/api/analysis")(engine.latest)
    app.get("/api/analysis/{key}")(engine.status)

    @app.post("/api/analysis/{key}/{action}")
    def control(key: str,action: str,background: BackgroundTasks):
        return engine.control(key,action,background)
