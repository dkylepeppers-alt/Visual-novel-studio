"""Durable receipts for one-tap requests. Only status checks may be retried."""
from contextlib import closing, contextmanager
import base64
import hashlib
import json
import sqlite3
import time
from typing import Literal
from uuid import uuid4

from fastapi import BackgroundTasks, HTTPException, Request
from pydantic import Field, ValidationError
from starlette.concurrency import run_in_threadpool

from studio_settings import Strict
from studio_inference import image_result, text_result, spicy_result, require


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


class Jobs:
    def __init__(self,store,prefs):
        self.store,self.prefs=store,prefs
        self.session=uuid4().hex
        with self.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(
                id TEXT PRIMARY KEY, project TEXT, target TEXT, task TEXT, provider TEXT,
                model TEXT, created INTEGER, state TEXT, session TEXT, remote TEXT,
                cost TEXT, error TEXT, profile TEXT, inputs TEXT)""")
            db.execute("UPDATE jobs SET state='interrupted' WHERE state='running'")

    @contextmanager
    def db(self):
        with closing(self.store.connect()) as db, db:
            db.row_factory=sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            yield db

    def output(self,key):
        return self.store.home/"results"/(key+".json")

    def list(self,project):
        with self.db() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM jobs WHERE project=? ORDER BY created DESC,rowid DESC LIMIT 100",(project,))]

    def reserve(self,job,background):
        require(job.text.strip(),"Enter text before generating.")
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
            profile=getattr(settings.defaults,job.task)
            if db.execute("SELECT 1 FROM jobs WHERE id=?",(job.id,)).fetchone():
                raise HTTPException(409,"This request already has a receipt. Check Generation history.")
            if db.execute("SELECT 1 FROM jobs WHERE project=? AND task=? AND target=? AND state='running'",
                          (job.project,job.task,job.target)).fetchone():
                raise HTTPException(409,"Already generating this item. Check Generation history.")
            self.capacity(db,settings)
            db.execute("""INSERT INTO jobs(id,project,target,task,provider,model,created,state,session,profile,inputs)
                       VALUES(?,?,?,?,?,?,?,'running',?,?,?)""",
                       (job.id,job.project,job.target,job.task,profile.provider,profile.model,int(time.time()),
                        self.session,profile.model_dump_json(),json.dumps([ref.digest for ref in job.references])))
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
            require(row and row["state"] in ("interrupted","failed") and row["remote"] and row["provider"]=="spicy",
                    "No resumable provider receipt.")
            self.capacity(db,settings)
            db.execute("UPDATE jobs SET state='running',session=?,error=NULL WHERE id=?",(self.session,key))
        background.add_task(self.perform,settings,key,None,row["remote"])
        return {"id":key}

    def perform(self,settings,key,job,remote=None):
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
                result=spicy_result(settings,remote,note)
            elif job.task in ("analysis","prompts"):
                result=text_result(settings,job,note)
            else:
                result=image_result(settings,job,note)
            if result.get("cost") is None:
                # A cost reported by task creation or an earlier poll stays with the saved result.
                with self.db() as db:
                    result["cost"]=noted.get("cost") or db.execute("SELECT cost FROM jobs WHERE id=?",(key,)).fetchone()[0]
            self.store.write(self.output(key),json.dumps(result).encode())
            with self.db() as db:
                db.execute("UPDATE jobs SET state='complete',cost=COALESCE(?,cost) WHERE id=?",(result.get("cost"),key))
        except Exception as exc:
            # Never expose upstream bodies, subprocess logs, credentials or prompts.
            error=exc.detail if isinstance(exc,HTTPException) else "Generation interrupted. Check provider records before resubmitting."
            with self.db() as db:
                db.execute("UPDATE jobs SET state='failed',error=? WHERE id=?",(error,key))

    def get(self,key):
        with self.db() as db:
            row=db.execute("SELECT * FROM jobs WHERE id=?",(key,)).fetchone()
        if not row:
            raise HTTPException(404,"Unknown job.")
        data=dict(row)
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
    def list_jobs(project: str):
        return jobs.list(project)

    @app.get("/api/jobs/{key}")
    def get_job(key: str):
        return jobs.get(key)

    @app.post("/api/jobs/{key}/resume",status_code=202)
    def resume(key: str,background: BackgroundTasks):
        return jobs.resume(key,background)
