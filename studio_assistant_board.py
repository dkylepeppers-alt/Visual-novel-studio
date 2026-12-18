"""Local storyboard validation and field-wise inverse patches. Never accept a model snapshot."""
import json
import subprocess

from fastapi import HTTPException

FIELDS = {"insert", "move", "split", "merge", "remove", "repair"}


def invoke(node, project, **payload):
    try:
        raw = subprocess.run(**node("edit.mjs"), input=json.dumps(dict(project=project, **payload)).encode(),
                             timeout=20, check=True).stdout
        return json.loads(raw)
    except FileNotFoundError:
        raise HTTPException(503, "Install Node 22.19+ to use Assistant.") from None
    except (OSError, ValueError, subprocess.SubprocessError):
        raise HTTPException(409, "Check the outline, placements and selected dependencies. Request a fresh comparison.") from None


def check_jobs(db, key, ids, *versions):
    """A complete job counts as registered when any given version of its frame holds the take."""
    for target in ids:
        for jid, state, task in db.execute("""SELECT id,state,task FROM jobs WHERE project IN
                (SELECT key FROM project_keys WHERE project=?) AND target=? AND task IN ('scenes','prompts')
                AND state IN ('running','queued','paused','interrupted','unknown','recoverable','complete')""",
                                     (str(key), target)):
            if state == "complete" and task == "prompts":
                continue
            if state != "complete" or not any(t.get("job") == jid for frames in versions
                                              for t in frames.get(target, {}).get("takes", [])):
                raise HTTPException(409, "Resolve pending or unregistered jobs before changing the storyboard.")


def delta(before, after):
    return {k: [k in before, before.get(k), k in after, after.get(k)] for k in before.keys() | after.keys()
            if before.get(k) != after.get(k) or (k in before) != (k in after)}


def inverse(project, updated, touched):
    old = {f["id"]: f for f in project["frames"]}
    new = {f["id"]: f for f in updated["frames"]}
    ids = touched | (old.keys() ^ new.keys())
    patch = dict(order=list(old), expected=list(new), frames={}, storyboard=delta(
        {k:project[k] for k in ("storyboard",) if k in project},
        {k:updated[k] for k in ("storyboard",) if k in updated}))
    for target in ids:
        patch["frames"][target] = delta(old.get(target, {}), new.get(target, {}))
    return patch


def restore(project, patch, blocked):
    def require(ok):
        if not ok:
            raise HTTPException(409, "Storyboard changed since this run. Review the conflicting edit.")

    def revert(item, fields):
        for name, (had, before, has, after) in fields.items():
            require((name in item) == has and item.get(name) == after)
            if had:
                item[name] = before
            else:
                item.pop(name, None)

    frames = {f["id"]:f for f in project["frames"]}
    require(list(frames) == patch["expected"])
    for target, changes in patch["frames"].items():
        frame = frames.setdefault(target, {})
        require(not blocked(frame) and not frame.get("pinned"))
        revert(frame, changes)
        if target not in patch["order"]:
            require(not frame and target not in project["queue"] and not any(
                (i.get("previous") or {}).get("frame") == target for f in project["frames"] for i in f.get("inputs", [])))
    project["frames"] = [frames[k] for k in patch["order"]]
    revert(project, patch["storyboard"])
