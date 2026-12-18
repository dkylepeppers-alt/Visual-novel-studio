"""Private, durable image batches. Only explicit enqueue creates new generation work."""
import asyncio
from contextlib import asynccontextmanager, closing
import hashlib
import json
import logging
import time
from typing import Literal
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, HTTPException, Request
from pydantic import Field, ValidationError
from starlette.concurrency import run_in_threadpool

from studio_inference import references, require, check_limits
from studio_jobs import Job, STALE
from studio_settings import Strict


class DiskLink(Strict):
    id: UUID
    revision: int = Field(ge=1)


class Batch(Strict):
    revision: int = Field(ge=0)
    items: list[Job] = Field(min_length=1)
    disk: DiskLink | None = None


class Sync(Strict):
    project: str
    revision: int = Field(ge=0)
    items: dict[str, Job | None]


def fingerprint(job):
    # The digests are checked against bytes at admission and dispatch. Sync needs no media uploads.
    data=job.model_dump(exclude={"id"})
    data["references"]=[r.digest for r in job.references]
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def save_quote(db,job):
    db.execute("""UPDATE jobs SET quote=(SELECT amount FROM image_quotes
        WHERE signature=? AND created>=?) WHERE id=?""",(fingerprint(job),int(time.time())-3600,job.id))


class Scheduler:
    def __init__(self,jobs):
        self.jobs=jobs
        with jobs.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS pending_images(
                id TEXT PRIMARY KEY, request TEXT NOT NULL, signature TEXT NOT NULL,
                disk TEXT, disk_revision INTEGER, synced INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS image_quotes(
                signature TEXT PRIMARY KEY, amount TEXT, created INTEGER)""")
            db.execute("CREATE INDEX IF NOT EXISTS jobs_batch ON jobs(batch,position)")
            db.execute("CREATE INDEX IF NOT EXISTS jobs_state ON jobs(state)")
            # A claimed item that never reached the transport is safe to dispatch.
            db.execute("""UPDATE jobs SET state='queued',error=NULL WHERE state='failed'
                AND submitted IS NULL AND remote IS NULL AND id IN (SELECT id FROM pending_images)""")
            db.execute("""DELETE FROM pending_images WHERE id IN
                (SELECT id FROM jobs WHERE state NOT IN ('queued','paused'))""")

    def quote(self,job):
        result=self.jobs.estimate(job)
        if result.get("estimate") is not None:
            now=int(time.time())
            with self.jobs.db() as db:
                db.execute("DELETE FROM image_quotes WHERE created<?",(now-3600,))
                db.execute("INSERT OR REPLACE INTO image_quotes VALUES(?,?,?)",
                           (fingerprint(job),result["estimate"],now))
        return result

    def validate(self,job):
        require(job.task in ("references","scenes") and job.target.strip(),"Choose an image target.")
        self.jobs.validate(job)
        try:
            references(job,10)
        except Exception:
            raise HTTPException(422,"Check the ordered reference images, tags and digests.") from None

    def enqueue(self,batch,audit=None):
        project=batch.items[0].project
        key=uuid4().hex
        seen=set()
        for job in batch.items:
            require(job.project==project,"A batch belongs to one project.")
            require((job.task,job.target) not in seen,"Duplicate batch target.")
            seen.add((job.task,job.target))
            self.validate(job)
        with self.jobs.prefs.lock(), self.jobs.db() as db:
            settings=self.jobs.prefs.read()
            disk=str(batch.disk.id) if batch.disk else None
            version=batch.disk.revision if batch.disk else None
            if disk and self.jobs.store.current(db,disk)[0]!=version:
                raise HTTPException(409,"Disk copy changed. Reopen it before queueing images.")
            for position,job in enumerate(batch.items,1):
                self.jobs.admit(db,settings,job,queued=True)
                signature=fingerprint(job)
                db.execute("""INSERT INTO pending_images VALUES(?,?,?,?,?,?)""",
                           (job.id,job.model_dump_json(),signature,disk,version,batch.revision))
                db.execute("""UPDATE jobs SET batch=?,position=?,snapshot=?,state='queued' WHERE id=?""",
                           (key,position,batch.revision,job.id))
                save_quote(db,job)
            if audit:
                audit(db,key)
        return {"batch":key,"count":len(batch.items)}

    @staticmethod
    def fail(db,key,reason):
        db.execute("UPDATE jobs SET state='failed',error=?,finished=? WHERE id=?",
                   (reason,int(time.time()),key))
        db.execute("DELETE FROM pending_images WHERE id=?",(key,))

    def sync(self,snapshot):
        changed=[]
        with self.jobs.db() as db:
            for key,current in snapshot.items.items():
                row=db.execute("""SELECT p.* FROM pending_images p JOIN jobs j USING(id)
                    WHERE p.id=? AND j.project=? AND j.state IN ('queued','paused')""",
                    (key,snapshot.project)).fetchone()
                if not row or snapshot.revision<=row["synced"]:
                    continue
                if current is None or fingerprint(current)!=row["signature"]:
                    self.fail(db,key,"Saved inputs or target changed. Review before generating.")
                    changed.append(key)
                else:
                    db.execute("UPDATE pending_images SET synced=? WHERE id=?",(snapshot.revision,key))
        return {"invalidated":changed}

    def control(self,key,action):
        before,after={"pause":("queued","paused"),"resume":("paused","queued"),
                      "cancel":("queued","cancelled")}[action]
        with self.jobs.db() as db:
            update=db.execute("""UPDATE jobs SET state=?,finished=? WHERE batch=? AND
                (state=? OR (?='cancel' AND state='paused'))""",
                (after,int(time.time()) if action=="cancel" else None,key,before,action))
            if action=="cancel":
                db.execute("DELETE FROM pending_images WHERE id IN (SELECT id FROM jobs WHERE batch=? AND state='cancelled')",(key,))
            return {"changed":update.rowcount}

    def claim(self):
        # Idle polling should not take a writer lock or open the credentials file.
        with closing(self.jobs.store.connect()) as read:
            if not read.execute("SELECT 1 FROM jobs WHERE state='queued' AND batch IS NOT NULL LIMIT 1").fetchone():
                return None
        with self.jobs.prefs.lock(),self.jobs.db() as db:
            row=db.execute("""SELECT j.id,p.disk,p.disk_revision,p.signature FROM jobs j
                LEFT JOIN pending_images p USING(id) WHERE j.state='queued' AND j.batch IS NOT NULL
                ORDER BY j.rowid LIMIT 1""").fetchone()
            if not row:
                return None
            settings=self.jobs.prefs.read()
            try:
                self.jobs.capacity(db,settings)
            except HTTPException:
                return None
            key=row["id"]
            try:
                request=db.execute("SELECT request FROM pending_images WHERE id=?",(key,)).fetchone()
                job=Job.model_validate_json(request[0])
                require(job.id==key and fingerprint(job)==row["signature"],"Queued request changed.")
                require(job.revision==settings.revision,STALE)
                if row["disk"]:
                    revision,_=self.jobs.store.current(db,row["disk"])
                    require(revision==row["disk_revision"],"Disk revision changed. Review and queue again.")
                self.jobs.held(db,job.project,job.target)
                check_limits(settings,job)
                self.validate(job)
            except Exception as exc:
                self.fail(db,key,exc.detail if isinstance(exc,HTTPException) else "Invalid queued request.")
                return False
            db.execute("UPDATE jobs SET state='running',session=? WHERE id=?",(self.jobs.session,key))
            return settings,key,job

    def perform(self,settings,key,job):
        try:
            self.jobs.perform(settings,key,job)
        finally:
            with self.jobs.db() as db:
                db.execute("DELETE FROM pending_images WHERE id=?",(key,))

    def restart_poll(self):
        key=self.jobs.restart[0]
        background=BackgroundTasks()
        try:
            self.jobs.resume(key,background)
        except HTTPException as exc:
            if exc.status_code==409 and "slots" in exc.detail:
                return None
            with self.jobs.db() as db:
                db.execute("UPDATE jobs SET state='unknown',error=? WHERE id=? AND state='interrupted'",
                           (exc.detail,key))
        self.jobs.restart.pop(0)
        return background

    async def run(self):
        active=set()
        try:
            while True:
                try:
                    if self.jobs.restart:
                        work=await asyncio.to_thread(self.restart_poll)
                        if work:
                            task=asyncio.create_task(work())
                    else:
                        work=await asyncio.to_thread(self.claim)
                        if work:
                            task=asyncio.create_task(asyncio.to_thread(self.perform,*work))
                    if work:
                        active.add(task)
                        task.add_done_callback(active.discard)
                    # SQLite reservations share capacity with analysis and single renders.
                    await asyncio.sleep(.05 if work is not None else .5)
                except Exception:
                    logging.exception("Image queue unavailable")
                    await asyncio.sleep(2)
        finally:
            if active:
                await asyncio.gather(*active,return_exceptions=True)


@asynccontextmanager
async def lifespan(app):
    worker=asyncio.create_task(app.state.scheduler.run())
    try:
        yield
    finally:
        worker.cancel()
        await asyncio.gather(worker,return_exceptions=True)


def install_batches(app,jobs,body):
    scheduler=app.state.scheduler=Scheduler(jobs)

    async def parse(request,model):
        try:
            return model.model_validate_json(await body(request))
        except ValidationError:
            raise HTTPException(422,"Check batch inputs.") from None

    @app.post("/api/batches",status_code=202)
    async def enqueue(request: Request):
        return await run_in_threadpool(scheduler.enqueue,await parse(request,Batch))

    @app.post("/api/batches/sync")
    async def sync(request: Request):
        return await run_in_threadpool(scheduler.sync,await parse(request,Sync))

    @app.get("/api/batches/activity")
    def activity(project:str):
        with jobs.db() as db:
            return [dict(r) for r in db.execute("""SELECT j.id,target,task,state,p.synced FROM jobs j
                LEFT JOIN pending_images p USING(id) WHERE project=? AND batch IS NOT NULL
                AND state IN ('queued','paused','running','complete') ORDER BY j.rowid""",(project,))]

    @app.post("/api/batches/{key}/{action}")
    def control(key:str,action:Literal["pause","resume","cancel"]):
        return scheduler.control(key,action)
