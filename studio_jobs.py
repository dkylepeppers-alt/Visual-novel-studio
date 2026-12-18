"""Durable receipts for one-tap requests. Only status checks may be retried."""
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

from studio_settings import ASPECTS, Strict
from studio_inference import (GAZE, OPENAI_SIZE, TerminalTask, check_limits, custom_result, effective, estimate, image_result,
                              options_of, require, spicy_result, text_result)


STALE="Provider settings changed in another window. Studio loaded the new settings. Check the provider shown and try again."


class Reference(Strict):
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    data: str = Field(max_length=34_000_000)


class Basis(Strict):
    """The dependency master the browser is about to send, and the approval it claims is current."""
    asset: str = Field(min_length=1,max_length=256)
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
            db.execute("""CREATE TABLE IF NOT EXISTS holds(
                token TEXT PRIMARY KEY, project TEXT, targets TEXT, created INTEGER)""")
            db.execute("UPDATE jobs SET state='interrupted' WHERE state='running'")

    @contextmanager
    def db(self):
        with closing(self.store.connect()) as db, db:
            db.row_factory=sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            yield db

    def output(self,key):
        return self.store.home/"results"/(key+".json")

    @staticmethod
    def row(row):
        data=dict(row)
        data["detail"]=json.loads(data["detail"]) if data.get("detail") else None
        return data

    def list(self,project,task=None):
        with self.db() as db:
            return [self.row(row) for row in db.execute(
                """SELECT * FROM jobs WHERE project=? AND (? IS NULL OR task=?)
                   ORDER BY created DESC,rowid DESC LIMIT 100""",(project,task,task))]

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

    def reserve(self,job,background):
        require(job.text.strip(),"Enter text before generating.")
        scene_checks(job)
        # Dependent reference jobs are checked again here, before a receipt or a provider request exists.
        if job.task=="references" and (job.references or job.basis):
            if len(job.basis)!=len(job.references):
                raise HTTPException(409,"A dependency is missing approval.")
            for basis,ref in zip(job.basis,job.references):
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
        with self.prefs.lock(), self.db() as db:
            settings=self.prefs.read()
            if settings.revision!=job.revision:
                raise HTTPException(409,STALE)
            check_limits(settings,job)
            profile=effective(settings,job) if job.task in ("references","scenes") else getattr(settings.defaults,job.task)
            if db.execute("SELECT 1 FROM jobs WHERE id=?",(job.id,)).fetchone():
                raise HTTPException(409,"This request already has a receipt. Check Generation history.")
            if db.execute("SELECT 1 FROM jobs WHERE project=? AND task=? AND target=? AND state='running'",
                          (job.project,job.task,job.target)).fetchone():
                raise HTTPException(409,"Already generating this item. Check Generation history.")
            self.held(db,job.project,job.target)
            self.capacity(db,settings)
            detail=dict(mode=job.mode,instruction=job.instruction or None,prompt_version=job.prompt_version,
                        inputs=[i.model_dump() for i in job.inputs])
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
        background.add_task(self.perform,settings,job.id,job)
        return {"id":job.id}

    @staticmethod
    def capacity(db,settings):
        busy=db.execute("""SELECT (SELECT COUNT(*) FROM jobs WHERE state='running') +
                         (SELECT COUNT(*) FROM analysis_runs WHERE state IN ('running','pausing','cancelling'))""").fetchone()[0]
        if busy>=settings.defaults.concurrency:
            raise HTTPException(409,"All generation slots are busy. Check Generation history.")

    def resume(self,key,background):
        settings=self.prefs.read()
        with self.db() as db:
            row=db.execute("SELECT * FROM jobs WHERE id=?",(key,)).fetchone()
            require(row and row["state"] in ("interrupted","failed") and row["remote"] and row["provider"] in ("spicy","custom_image"),
                    "No resumable provider receipt.")
            require(not row["terminal"], "Provider task already ended.")
            if row["provider"]=="custom_image":
                endpoint=hashlib.sha256(settings.endpoints["custom_image"].encode()).hexdigest()
                require(json.loads(row["detail"] or "{}").get("endpoint_hash")==endpoint,
                        "Cannot verify the original custom image endpoint. Check the receipt and settings.")
            self.held(db,row["project"],row["target"])
            self.capacity(db,settings)
            db.execute("UPDATE jobs SET state='running',session=?,error=NULL WHERE id=?",(self.session,key))
        background.add_task(self.perform,settings,key,None,row["remote"],row["provider"])
        return {"id":key}

    def perform(self,settings,key,job,remote=None,provider="spicy"):
        noted={}
        def note(field,value):
            # Persist task receipts and reported costs as soon as the provider returns them,
            # so a later download, validation or storage failure keeps them in Queue.
            if field not in ("remote","cost") or noted.get(field)==value:
                return
            noted[field]=value
            with self.db() as db:
                db.execute(f"UPDATE jobs SET {field}=? WHERE id=?",(value,key))
        try:
            if remote:
                result=(custom_result if provider=="custom_image" else spicy_result)(settings,remote,note)
            elif job.task in ("analysis","prompts"):
                result=text_result(settings,job,note)
            else:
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
                    db.execute("UPDATE jobs SET state='complete',cost=COALESCE(?,cost) WHERE id=?",(result.get("cost"),key))
                return
            self.store.write(self.output(key),json.dumps(result).encode())
            with self.db() as db:
                db.execute("UPDATE jobs SET state='complete',cost=COALESCE(?,cost) WHERE id=?",(result.get("cost"),key))
        except Exception as exc:
            # Never expose upstream bodies, subprocess logs, credentials or prompts.
            error=exc.detail if isinstance(exc,HTTPException) else "Generation interrupted. Check provider records before resubmitting."
            with self.db() as db:
                db.execute("UPDATE jobs SET state='failed',error=?,terminal=? WHERE id=? AND state='running'",
                           (error,exc.outcome if isinstance(exc,TerminalTask) else None,key))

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
        return await run_in_threadpool(jobs.estimate,job)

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
