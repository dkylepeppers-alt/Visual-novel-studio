# Phase 1B · Disk project layout and media files

**Status — planned.** One implementation PR, delivered before [Phase 5](PHASE-5.md). The [integration roadmap](INTEGRATION-PLAN.md#1-local-backend-and-storage) tracks delivery. This document defines proposed behavior.

Phase 1 stores each disk revision as one complete JSON snapshot of up to 128 MiB with every image embedded. Reference masters, scene takes and queue results multiply that size with every save. This phase keeps images as content-addressed files, writes the readable project directory promised in the roadmap and leaves `project.json` as the single authoritative record. It also closes the private file projections left open by 3C.

## The phone workflow

1. **Save to disk** and **Save revision** behave as they do today. The browser sends only media the server does not already hold, then the project JSON with digests in place of image data. Progress shows media uploaded and remaining.
2. **Open copy** from Disk projects downloads the JSON and then any media missing from IndexedDB. A project opens as soon as its text loads. Images fill in as they arrive.
3. **More → Settings → Disk storage** shows the project's revision count, media count and size on disk. **Remove unused media** lists files no revision references and deletes them only after a second tap. Nothing is collected automatically.
4. Browser-only mode is unchanged. **Export project** still produces a self-contained vns/1 JSON with embedded images.

## Directory layout

```text
projects/<id>/
  project.json            # pointer copy of the current revision, rewritten after publish
  manuscript/original.md
  revisions/<digest>/project.json
  media/<sha256>          # immutable image bytes, digest-checked
  characters/ locations/ objects/   # one JSON projection per production record
  references/<asset>.json # asset label, digest, role and linked records
  scenes/F001/
    scene.json            # frame without image bytes
    prompt.md
    takes/<version>.json  # take metadata pointing at media/<sha256>
  renders/                # reserved for Phase 8 exports
  jobs/<job>.json         # copy of the job receipt and result metadata
  history/<frame>.jsonl   # decisions and approvals in order
  exports/
```

| Rule | Behavior |
| --- | --- |
| Authority | `revisions/<digest>/project.json` is authoritative. Every other file is a projection regenerated from it. A projection that differs from the current revision is reported, never read back silently. Reading edits back is Phase 9. |
| Media identity | File name is the lowercase SHA-256 of the bytes. The server recomputes the digest before publishing and rejects a mismatch. Accept PNG, JPEG and WebP up to 25 MB, the existing image limit. |
| Snapshot format | An image record keeps `sha256`, `bytes` and `type`. A disk snapshot omits `src`. The server rejects a save whose referenced digests are not all present. |
| Compatibility | Existing snapshots with embedded data URLs still open. The next **Save revision** writes the new form. vns/1 import and export stay unchanged. |
| Atomicity | Write media first, then the revision file, then publish in SQLite, then regenerate projections. An interrupted save leaves only unreferenced media or a stale projection. Startup reruns projection for the current revision. |

## Server routes

| Route | Purpose |
| --- | --- |
| `POST /api/projects/{key}/media/missing` | Body lists digests. Returns those not on disk. |
| `PUT /api/projects/{key}/media/{sha256}` | Store image bytes. Idempotent. Verify digest, type and size. |
| `GET /api/projects/{key}/media/{sha256}` | Return bytes with the stored type. |
| `GET /api/projects/{key}/storage` | Revision count, media count, total bytes and unreferenced media. |
| `POST /api/projects/{key}/media/collect` | Delete media referenced by no revision. Requires the current revision number. |

New projects need the media for their first save, so `POST /api/projects` accepts a staging key from a preceding media upload. Confirm the exact flow against `Projects.save` before coding. Keep the per-launch session, local-only binding and JSON content checks. Raise the snapshot limit only for the JSON, which now excludes images.

## Revision safety

- Stale revisions are rejected exactly as today. Uploading media never changes the current revision.
- Two tabs saving the same image upload it once. A failed media upload leaves the previous revision current.
- Garbage collection holds the database lock, rechecks every revision and never deletes media referenced by any revision, including older ones.
- Projections never include credentials, launch tokens or provider settings.

## Acceptance checklist

- [ ] Save, reopen and save again a synthetic project with references, takes, alternate masters and decisions. Verify unchanged media is not re-uploaded and digests match.
- [ ] Open an existing embedded-image snapshot, save it, and confirm the new revision is image-free and renders identically.
- [ ] Interrupt between media write, revision write, publish and projection. Restart and verify the current revision opens and projections are regenerated.
- [ ] Reject a corrupted media file, a wrong digest, an unsupported type and a save that references missing media.
- [ ] Verify projections match the revision field by field, and that `Remove unused media` keeps every referenced digest.
- [ ] Test on Debian PRoot, at 320, 360, 390 and 412 CSS pixels, and offline after reload.
- [ ] Update the roadmap, README, START-HERE and TOOLS. Bump the service-worker cache. Run all repository checks with synthetic fixtures, verify CI and confirm the merged result on main before marking Phase 1B delivered.
