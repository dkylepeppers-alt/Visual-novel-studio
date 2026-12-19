"""Durable receipts for one-tap requests. Only status checks may be retried."""
from decimal import Decimal, localcontext
from contextlib import closing, contextmanager
import base64
import hashlib
import json
import sqlite3
import time
import re
from typing import Literal, Optional, Union
from uuid import uuid4

from fastapi import BackgroundTasks, HTTPException, Request
from pydantic import Field, ValidationError, field_validator
from starlette.concurrency import run_in_threadpool

from studio_settings import ASPECTS, Strict, task_profile
from studio_inference import (GAZE, OPENAI_SIZE, TerminalTask, check_limits, custom_result, effective, estimate, image_data, image_result,
                              options_of, require, spicy_result, text_result)


STALE="Provider settings changed in another window. Studio loaded the new settings. Check the provider shown and try again."


class Reference(Strict):
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    data: str = Field(max_length=34_000_000)


class Basis(Strict):
    """The dependency master the browser is about to send, and the approval it claims is current."""
    asset: str = Field(min_length=1,max_length=256)
    role: str = Field(default="Reference",max_length=200)
    version: str = Field(pattern=r"^v[1-9][0-9]{0,6}$")
    selected: str = Field(pattern=r"^v[1-9][0-9]{0,6}$")
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


# Fields an option may never replace in a provider request.
RESERVED = {"prompt","model","n","image","images","image_urls","input_references","aspect_ratio","resolution",
            "size","output_format","response_format"}
# A merge holds both frame IDs against new jobs for at most this many seconds.
HOLD = 120


class Render(Strict):
    """Phase 6. A scene's image profile overrides. Unset fields keep the server default."""
    provider: Optional[Literal["spicy","nano","openai","xai","custom_image"]] = None
    model: Optional[str] = Field(default=None,max_length=256)
    aspect: Optional[Literal[ASPECTS]] = None
    resolution: Optional[Literal["1k","2k","3k","4k"]] = None
    options: dict[str, Union[bool,int,float,str]] = Field(default_factory=dict)

    @field_validator("options")
    @classmethod
    def plain_options(cls,values):
        if len(values)>12:
            raise ValueError
        for key,value in values.items():
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}",key) or key in RESERVED:
                raise ValueError
            if isinstance(value,str) and len(value)>200:
                raise ValueError
        return values


class Input(Strict):
    """Phase 6. The source of one scene reference, in slot order: an asset master or an earlier frame's selected take."""
    slot: int = Field(ge=1,le=10)
    role: str = Field(max_length=200)
    source: Literal["asset","previous"]
    id: str = Field(min_length=1,max_length=256)
    version: Optional[str] = Field(default=None,pattern=r"^v[1-9][0-9]{0,6}$")
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class Job(Strict):
    id: str = Field(pattern="^[a-f0-9-]{36}$")
    project: str = Field(min_length=1,max_length=256)
    target: str = Field(max_length=256)
    task: Literal["analysis","prompts","references","scenes"]
    framing: Literal["free","face","figure"]="free"
    text: str = Field(min_length=1,max_length=2_000_000)
    references: list[Reference] = Field(default_factory=list,max_length=10)
    basis: list[Basis] = Field(default_factory=list,max_length=10)
    revision: int
    mode: Literal["draft","rewrite"] = "draft"
    instruction: str = Field(default="",max_length=2000)
    render: Optional[Render] = None
    inputs: list[Input] = Field(default_factory=list,max_length=10)
    prompt_version: Optional[int] = Field(default=None,ge=0,le=1_000_000)


class Hold(Strict):
    project: str = Field(min_length=1,max_length=256)
    targets: list[str] = Field(min_length=1,max_length=2)


def scene_checks(job):
    """Scene inputs match the bytes sent, slot for slot. Expression or gaze is never a binding."""
    if job.task!="scenes":
        require(not job.inputs and job.render is None,"Render settings and scene inputs apply to scenes only.")
        require(job.mode=="draft" or job.task=="prompts","Rewrite applies to prompts only.")
        if job.task=="prompts" and job.mode=="rewrite":
            require(job.instruction.strip(),"Type an instruction for the rewrite.")
        return
    if len(job.inputs)!=len(job.references):
        raise HTTPException(409,"Check reference order before generating.")
    for slot,(item,ref) in enumerate(zip(job.inputs,job.references),1):
        require(item.slot==slot,"Check reference order before generating.")
        require(not GAZE.search(item.role),"Describe expression and gaze in the prompt, not as a reference.")
        if item.digest!=ref.digest:
            raise HTTPException(409,"A reference changed. Review it before generating.")
        require(item.source=="asset" or item.version,"A previous-frame input needs its take version.")
    require(len({r.digest for r in job.references})==len(job.references),"The same image is attached twice.")


class Jobs:
    def __init__(self,store,prefs):
        self.store,self.prefs=store,prefs
        self.session=uuid4().hex
        with self.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(
                id TEXT PRIMARY KEY, project TEXT, target TEXT, task TEXT, provider TEXT,
                model TEXT, created INTEGER, state TEXT, session TEXT, remote TEXT,
                cost TEXT, error TEXT, profile TEXT, inputs TEXT)""")
            # Phase 6 adds request detail: mode, instruction, prompt version, input sources and settings.
            if "detail" not in {row[1] for row in db.execute("PRAGMA table_info(jobs)")}:
                db.execute("ALTER TABLE jobs ADD COLUMN detail TEXT")
            if "terminal" not in {row[1] for row in db.execute("PRAGMA table_info(jobs)")}:
                db.execute("ALTER TABLE jobs ADD COLUMN terminal TEXT")
                for outcome in ("failed","expired","canceled"):
                    db.execute("UPDATE jobs SET terminal=? WHERE state='failed' AND error=?",
                               (outcome, "Provider task "+outcome+"."))
            # Assistant turns share generation capacity. studio_assistant owns this table.
            db.execute("""CREATE TABLE IF NOT EXISTS assistant_runs(
                project TEXT, run TEXT, thread TEXT, state TEXT, content TEXT, PRIMARY KEY(project,run))""")
            db.execute("""CREATE TABLE IF NOT EXISTS holds(
                token TEXT PRIMARY KEY, project TEXT, targets TEXT, created INTEGER)""")
            columns={r[1] for r in db.execute("PRAGMA table_info(jobs)")}
            for name,kind in (("submitted","INTEGER"),("finished","INTEGER"),("checked","TEXT"),("batch","TEXT"),
                              ("position","INTEGER"),("quote","TEXT"),("snapshot","INTEGER")):
                if name not in columns:
                    db.execute(f"ALTER TABLE jobs ADD COLUMN {name} {kind}")
            db.execute("CREATE INDEX IF NOT EXISTS jobs_target ON jobs(project,task,target,state)")
            self.restart=[]
            # Legacy failures have no durable send marker. Treat them conservatively once.
            states=("running","failed","interrupted") if "submitted" not in columns else ("running","recoverable")
            for row in db.execute("SELECT * FROM jobs WHERE state IN ("+",".join("?"*len(states))+")",states).fetchall():
                if row["task"] not in ("references","scenes"):
                    if row["state"]=="running":
                        db.execute("UPDATE jobs SET state='interrupted' WHERE id=?",(row["id"],))
                    continue
                staged=self.pending(row["id"]).is_file()
                if row["state"]=="recoverable" and not staged:
                    continue
                if self.restore(db,row):
                    continue
                sent="submitted" not in columns or row["submitted"] is not None or row["remote"]
                local=staged and self.valid_pending(row["id"])
                state=self.outcome(row,row["terminal"],local) if sent or staged else "failed"
                if row["state"]=="running" and (local or state=="interrupted" or
                        state=="recoverable" and row["remote"] and not row["terminal"]):
                    self.restart.append(row["id"])
                db.execute("UPDATE jobs SET state=?,error=COALESCE(error,?) WHERE id=?",
                           (state,"Check provider records." if sent else "Stopped before submission.",row["id"]))

    def pending(self,key):
        return self.output(key).with_suffix(".pending")

    def valid_pending(self,key):
        try:
            image_data(self.pending(key).read_bytes())
            return True
        except Exception:
            return False

    def outcome(self,row,terminal,local):
        if local:
            return "recoverable"
        if row["checked"] and json.loads(row["checked"])["disposition"]=="charged":
            return "recoverable"
        if row["cost"] and Decimal(row["cost"])>0:
            return "recoverable"
        if not terminal and row["remote"] and row["provider"] in ("spicy","custom_image"):
            return "interrupted"
        return "unknown"

    def restore(self,db,row):
        # A crash can occur between atomic replacement of the result and SQLite commit.
        try:
            result=json.loads(self.output(row["id"]).read_bytes())
            if not isinstance(result,dict) or not isinstance(result.get("image"),str):
                return False
            image=result["image"]
            if image_data(base64.b64decode(image.split(",",1)[1],validate=True))!=image:
                return False
        except Exception:
            return False
        db.execute("""UPDATE jobs SET state='complete',error=NULL,cost=COALESCE(?,cost),
                      finished=? WHERE id=?""",(result.get("cost"),int(time.time()),row["id"]))
        return True

    def reconcile(self,key,decision):
        with self.db() as db:
            row=db.execute("SELECT * FROM jobs WHERE id=?",(key,)).fetchone()
            if not row or row["task"] not in ("references","scenes") or row["state"] not in ("unknown","interrupted"):
                raise HTTPException(409,"Refresh Queue to check the current outcome.")
            now=int(time.time())
            charged=decision=="charged"
            evidence=dict(source="user",time=now,terminal=not charged,disposition=decision)
            state="recoverable" if charged else "failed"
            db.execute("""UPDATE jobs SET state=?,checked=?,finished=?,error=?,terminal=COALESCE(terminal,?) WHERE id=?""",
                       (state,json.dumps(evidence),None if charged else now,
                        "Charge confirmed." if charged else "Confirmed ended without charge.",None if charged else "ended-uncharged",key))
            return {"state":state}

    def costs(self,project):
        # Include receipts outside the recent history window. Avoid binary floating-point rounding.
        with self.db() as db, localcontext() as ctx:
            ctx.prec=96
            groups={}
            batches={}
            for row in db.execute("SELECT provider,model,cost,quote,batch FROM jobs WHERE project=?",(project,)):
                key=row["provider"],row["model"]
                if row["batch"]:
                    batch=batches.setdefault(row["batch"],dict(reported=None,estimate=None,missing=0,unquoted=0))
                    for field,source,missing in (("reported","cost","missing"),("estimate","quote","unquoted")):
                        if row[source] is None:
                            batch[missing]+=1
                        else:
                            batch[field]=(batch[field] or Decimal(0))+Decimal(row[source])
                group=groups.setdefault(key,dict(provider=key[0],model=key[1],reported=Decimal(0),estimate=None,missing=0,count=0,unquoted=0))
                group["count"]+=1
                if row["quote"] is None:
                    group["unquoted"]+=1
                else:
                    group["estimate"]=(group["estimate"] or Decimal(0))+Decimal(row["quote"])
                if row["cost"] is None:
                    group["missing"]+=1
                else:
                    group["reported"]+=Decimal(row["cost"])
            total=sum((g["reported"] for g in groups.values()),Decimal(0))
            for g in groups.values():
                g["reported"]=format(g["reported"].normalize(),"f") if g["count"]>g["missing"] else None
            quoted=[g["estimate"] for g in groups.values() if g["estimate"] is not None]
            for item in (*groups.values(),*batches.values()):
                for name in ("estimate","reported"):
                    if isinstance(item[name],Decimal):
                        item[name]=format(item[name].normalize(),"f")
            return dict(models=list(groups.values()),batches=batches,
                        estimate=format(sum(quoted).normalize(),"f") if quoted else None,reported=format(total.normalize(),"f") if any(
                g["reported"] is not None for g in groups.values()) else None)

    @contextmanager
    def db(self):
        with closing(self.store.connect()) as db, db:
            db.row_factory=sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            yield db

    def output(self,key):
        return self.store.home/"results"/(key+".json")

    def row(self,row):
        data=dict(row)
        if data["state"]=="recoverable":
            data["local_result"]=self.valid_pending(row["id"])
        data["detail"]=json.loads(data["detail"]) if data.get("detail") else None
        data["checked"]=json.loads(data["checked"]) if data.get("checked") else None
        return data

    def list(self,project,task=None):
        with self.db() as db:
            return [self.row(row) for row in db.execute(
                """WITH recent AS (SELECT id FROM jobs WHERE project=? AND (? IS NULL OR task=?)
                       ORDER BY created DESC,rowid DESC LIMIT 100)
                   SELECT * FROM jobs WHERE project=? AND (? IS NULL OR task=?)
                   AND (id IN recent OR state IN ('unknown','recoverable','interrupted','running','queued','paused')
                   OR batch IN (SELECT batch FROM jobs WHERE id IN recent OR state IN ('queued','paused','running','interrupted','recoverable','unknown')))
                   ORDER BY created DESC,rowid DESC""",(project,task,task,project,task,task))]

    @staticmethod
    def held(db,project,target):
        db.execute("DELETE FROM holds WHERE created<?",(int(time.time())-HOLD,))
        for (targets,) in db.execute("SELECT targets FROM holds WHERE project=?",(project,)):
            if target in json.loads(targets):
                raise HTTPException(409,"This scene is being merged. Try again in a moment.")

    def hold(self,hold):
        """Serialize a merge with job admission: no new job for either frame until the merge is saved."""
        token=uuid4().hex
        with self.db() as db:
            for target in hold.targets:
                self.held(db,hold.project,target)
            marks=",".join("?"*len(hold.targets))
            rows=[dict(r) for r in db.execute(
                f"SELECT id,target,task,state,remote,terminal,created FROM jobs WHERE project=? AND target IN ({marks})",
                (hold.project,*hold.targets))]
            db.execute("INSERT INTO holds VALUES(?,?,?,?)",(token,hold.project,json.dumps(hold.targets),int(time.time())))
        return {"token":token,"jobs":rows}

    def release(self,token):
        with self.db() as db:
            db.execute("DELETE FROM holds WHERE token=?",(token,))
        return {"released":token}

    def estimate(self,job):
        scene_checks(job)
        settings=self.prefs.read()
        if settings.revision!=job.revision:
            raise HTTPException(409,STALE)
        return estimate(settings,job)

    def validate(self,job):
        require(job.text.strip(),"Enter text before generating.")
        scene_checks(job)
        # Dependent reference jobs are checked again here, before a receipt or a provider request exists.
        if job.task=="references" and (job.references or job.basis):
            if len(job.basis)!=len(job.references):
                raise HTTPException(409,"A dependency is missing approval.")
            for basis,ref in zip(job.basis,job.references):
                require(not GAZE.search(basis.role),"Describe expressions in the prompt.")
                if basis.version!=basis.selected:
                    raise HTTPException(409,"Accept only approval of the current take.")
                if basis.digest!=ref.digest:
                    raise HTTPException(409,"A dependency changed. Review it before generating.")
                try:
                    raw=base64.b64decode(ref.data,validate=True)
                except Exception:
                    raise HTTPException(422,"Reference image hash mismatch.") from None
                if hashlib.sha256(raw).hexdigest()!=ref.digest:
                    raise HTTPException(422,"Reference image hash mismatch.")
    def reserve(self,job,background):
        self.validate(job)
        with self.prefs.lock(), self.db() as db:
            settings=self.prefs.read()
            self.admit(db,settings,job)
            if job.task in ("scenes","references"):
                from studio_batches import save_quote
                save_quote(db,job)
        background.add_task(self.perform,settings,job.id,job)
        return {"id":job.id}

    def admit(self,db,settings,job,queued=False):
        """Reserve one target within the caller's immediate transaction."""
        if settings.revision!=job.revision:
            raise HTTPException(409,STALE)
        check_limits(settings,job)
        profile=effective(settings,job) if job.task in ("references","scenes") else task_profile(settings.defaults,job.task)
        if db.execute("SELECT 1 FROM jobs WHERE id=?",(job.id,)).fetchone():
            raise HTTPException(409,"This request already has a receipt. Check Generation history.")
        if job.task in ("references","scenes") and db.execute(
                """SELECT 1 FROM jobs WHERE project=? AND task=? AND target=?
                   AND state IN ('queued','paused','unknown','interrupted','recoverable')""",
                (job.project,job.task,job.target)).fetchone():
            raise HTTPException(409,"Unresolved image request. Check Queue before generating again.")
        if db.execute("SELECT 1 FROM jobs WHERE project=? AND task=? AND target=? AND state='running'",
                      (job.project,job.task,job.target)).fetchone():
            raise HTTPException(409,"Already generating this item. Check Generation history.")
        self.held(db,job.project,job.target)
        if not queued:
            self.capacity(db,settings)
        detail=dict(mode=job.mode,instruction=job.instruction or None,prompt_version=job.prompt_version,
                    inputs=[i.model_dump() for i in job.inputs])
        if job.basis:
            detail["basis"]=[b.model_dump() for b in job.basis]
        if job.task in ("references","scenes"):
            detail["settings"]=dict(provider=profile.provider,model=profile.model,aspect=profile.aspect,
                                    resolution=profile.resolution,options=options_of(job))
            if profile.provider=="openai":
                detail["settings"].pop("resolution")
                detail["settings"]["size"]=OPENAI_SIZE[profile.aspect]
            if profile.provider=="custom_image":
                detail["endpoint_hash"]=hashlib.sha256(settings.endpoints["custom_image"].encode()).hexdigest()
        db.execute("""INSERT INTO jobs(id,project,target,task,provider,model,created,state,session,profile,inputs,detail)
                   VALUES(?,?,?,?,?,?,?,'running',?,?,?,?)""",
                   (job.id,job.project,job.target,job.task,profile.provider,profile.model,int(time.time()),
                    self.session,json.dumps(detail["settings"]) if profile.provider=="openai" and "settings" in detail else profile.model_dump_json(),json.dumps([ref.digest for ref in job.references]),
                    json.dumps(detail)))

    @staticmethod
    def capacity(db,settings):
        busy=db.execute("""SELECT (SELECT COUNT(*) FROM jobs WHERE state='running') +
                         (SELECT COUNT(*) FROM analysis_runs WHERE state IN ('running','pausing','cancelling')) +
                         (SELECT COUNT(*) FROM assistant_runs WHERE state='running')""").fetchone()[0]
        if busy>=settings.defaults.concurrency:
            raise HTTPException(409,"All generation slots are busy. Check Generation history.")

    def resume(self,key,background):
        settings=self.prefs.read()
        with self.db() as db:
            row=db.execute("SELECT * FROM jobs WHERE id=?",(key,)).fetchone()
            require(row and row["state"] in ("interrupted","recoverable","unknown") and
                    row["task"] in ("scenes","references"),"No resumable provider receipt.")
            local=self.valid_pending(key)
            poll=row["remote"] and row["provider"] in ("spicy","custom_image") and not row["terminal"]
            require(local or row["remote"] and row["provider"] in ("spicy","custom_image"),
                    "No resumable provider receipt.")
            require(local or not row["terminal"], "Provider task already ended.")
            if poll and row["provider"]=="custom_image":
                endpoint=hashlib.sha256(settings.endpoints["custom_image"].encode()).hexdigest()
                poll=json.loads(row["detail"] or "{}").get("endpoint_hash")==endpoint
                require(local or poll,
                        "Cannot verify the original custom image endpoint. Check the receipt and settings.")
            self.held(db,row["project"],row["target"])
            self.capacity(db,settings)
            db.execute("UPDATE jobs SET state='running',session=?,error=NULL WHERE id=?",(self.session,key))
        background.add_task(self.perform,settings,key,None,row["remote"] if poll else None,row["provider"])
        return {"id":key}

    def perform(self,settings,key,job,remote=None,provider="spicy"):
        noted={}
        def note(field,value):
            # Persist task receipts and reported costs as soon as the provider returns them,
            # so a later download, validation or storage failure keeps them in Queue.
            if field=="download":
                self.store.write(self.pending(key),value)
                return
            if field not in ("remote","cost","submitted") or noted.get(field)==value:
                return
            if field=="submitted":
                value=int(time.time())
            noted[field]=value
            with self.db() as db:
                db.execute(f"UPDATE jobs SET {field}=? WHERE id=?",(value,key))
        try:
            result=None
            if job is None and self.pending(key).is_file():
                try:
                    result=dict(image=image_data(self.pending(key).read_bytes()))
                except Exception:
                    if not remote:
                        raise
            if result is None and job is None:
                require(remote,"No saved result is available.")
                result=(custom_result if provider=="custom_image" else spicy_result)(settings,remote,note)
            elif job and job.task in ("analysis","prompts"):
                result=text_result(settings,job,note)
            elif job:
                result=image_result(settings,job,note)
            if result.get("cost") is None:
                # A cost reported by task creation or an earlier poll stays with the saved result.
                with self.db() as db:
                    result["cost"]=noted.get("cost") or db.execute("SELECT cost FROM jobs WHERE id=?",(key,)).fetchone()[0]
            if job and job.task=="analysis":
                with self.db() as db:
                    if db.execute("SELECT state FROM jobs WHERE id=?",(key,)).fetchone()[0]!="running":
                        return
                    self.store.write(self.output(key),json.dumps(result).encode())
                    db.execute("UPDATE jobs SET state='complete',finished=strftime('%s','now'),cost=COALESCE(?,cost) WHERE id=?",(result.get("cost"),key))
                return
            self.store.write(self.output(key),json.dumps(result).encode())
            with self.db() as db:
                db.execute("UPDATE jobs SET state='complete',finished=strftime('%s','now'),cost=COALESCE(?,cost) WHERE id=?",(result.get("cost"),key))
            if job is None or job.task in ("references","scenes"):
                self.pending(key).unlink(missing_ok=True)
        except Exception as exc:
            # Never expose upstream bodies, subprocess logs, credentials or prompts.
            error=exc.detail if isinstance(exc,HTTPException) else "Generation interrupted. Check provider records before resubmitting."
            with self.db() as db:
                row=db.execute("SELECT * FROM jobs WHERE id=?",(key,)).fetchone()
                terminal=exc.outcome if isinstance(exc,TerminalTask) else None
                state="failed"
                if row["task"] in ("scenes","references"):
                    if self.restore(db,row):
                        return
                    if row["submitted"] is not None or row["remote"] or self.pending(key).is_file():
                        state=self.outcome(row,terminal,self.valid_pending(key))
                db.execute("""UPDATE jobs SET state=?,error=?,terminal=?,finished=?
                              WHERE id=? AND state='running'""",
                           (state,error,terminal,int(time.time()) if terminal or state=="failed" else None,key))

    def get(self,key):
        with self.db() as db:
            row=db.execute("SELECT * FROM jobs WHERE id=?",(key,)).fetchone()
        if not row:
            raise HTTPException(404,"Unknown job.")
        data=self.row(row)
        if row["state"]=="complete":
            result=json.loads(self.output(row["id"]).read_bytes())
            if result.get("cost") is None:
                result.pop("cost",None)
            data.update(result)
        return data


def install_jobs(app,store,preferences,body):
    from studio_analysis import install_analysis
    jobs=Jobs(store,preferences)
    install_analysis(app,jobs,body,STALE)
    from studio_batches import install_batches
    install_batches(app,jobs,body)

    @app.post("/api/jobs",status_code=202)
    async def create_job(request: Request,background: BackgroundTasks):
        raw=await body(request)
        try:
            job=Job.model_validate_json(raw)
        except ValidationError:
            raise HTTPException(422,"Check generation inputs and image sizes.") from None
        return await run_in_threadpool(jobs.reserve,job,background)

    @app.get("/api/jobs")
    def list_jobs(project: str,task: Optional[str]=None):
        return jobs.list(project,task)

    @app.post("/api/jobs/estimate")
    async def estimate_job(request: Request):
        raw=await body(request)
        try:
            job=Job.model_validate_json(raw)
        except ValidationError:
            raise HTTPException(422,"Check generation inputs and image sizes.") from None
        return await run_in_threadpool(app.state.scheduler.quote,job)

    @app.post("/api/jobs/hold")
    async def hold(request: Request):
        try:
            item=Hold.model_validate_json(await body(request))
        except ValidationError:
            raise HTTPException(422,"Check the frames to hold.") from None
        return await run_in_threadpool(jobs.hold,item)

    @app.delete("/api/jobs/hold/{token}")
    def release(token: str):
        return jobs.release(token)

    @app.get("/api/jobs/costs")
    def costs(project: str):
        return jobs.costs(project)

    @app.post("/api/jobs/{key}/check/{decision}")
    def reconcile(key: str,decision: Literal["charged","ended-uncharged"]):
        return jobs.reconcile(key,decision)

    @app.get("/api/jobs/{key}")
    def get_job(key: str):
        return jobs.get(key)

    @app.post("/api/jobs/{key}/cancel")
    def cancel_analysis(key: str):
        with jobs.db() as db:
            changed=db.execute("""UPDATE jobs SET state='cancelled',error='Cancelled locally. The provider may still charge.'
                                WHERE id=? AND task='analysis' AND state='running'""",(key,))
            if not changed.rowcount:
                raise HTTPException(409,"Analysis is no longer running. Refresh its status.")
        return {"state":"cancelled"}

    @app.post("/api/jobs/{key}/resume",status_code=202)
    def resume(key: str,background: BackgroundTasks):
        return jobs.resume(key,background)
