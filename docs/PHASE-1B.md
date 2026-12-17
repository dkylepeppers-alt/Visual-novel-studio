# Phase 1B · Disk project layout and media files

**Status — delivered in [PR #19](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/19) and verified on main; Debian PRoot testing remains.** See the [integration roadmap](INTEGRATION-PLAN.md#1-local-backend-and-storage) for what ships and what remains. One implementation PR, delivered before [Phase 5](PHASE-5.md). The [integration roadmap](INTEGRATION-PLAN.md#1-local-backend-and-storage) tracks delivery. This document defines proposed behavior.

Phase 1 stores each disk revision as one complete JSON snapshot of up to 128 MiB with every image embedded. Reference masters, scene takes and queue results multiply that size with every save. This phase keeps images as content-addressed files, writes the readable project directory promised in the roadmap and uses the immutable revision published by SQLite as the project record. It also closes the private file projections left open by 3C.

## The phone workflow

1. **Save to disk** and **Save revision** behave as they do today. The browser sends only media the server does not already hold, then the project JSON with digests in place of image data. Progress shows media uploaded and remaining.
2. **Open copy** from Disk projects downloads the JSON and then any media missing from IndexedDB. A project opens as soon as its text loads. Images fill in as they arrive.
3. **More → Settings → Disk storage** shows the project's revision count, media count and size on disk. **Remove unused media** lists files no revision references and deletes them only after a second tap. Nothing is collected automatically.
4. Browser-only mode is unchanged. **Export project** still produces a self-contained vns/1 JSON with embedded images.

## Directory layout

```text
projects/<id>/
  project.json            # pointer copy of the current revision, refreshed after conflict checks
  manuscript/original.md
  manuscript/revisions/
  manuscript/passages.json
  manuscript/structure.json
  analysis/manifest.json
  analysis/configuration.json
  analysis/overview.json
  analysis/checkpoints/
  analysis/revisions/
  analysis/conflicts.json
  entities/characters/
  entities/locations/
  entities/wardrobes/
  entities/objects/
  relationships/relationships.json
  continuity/events.json
  continuity/timeline.json
  continuity/states.json
  narrative/chapters.json
  narrative/scenes.json
  narrative/beats.json
  narrative/anchors.json
  production/reference-plan.json
  revisions/<digest>/project.json
  media/<sha256>          # immutable image bytes, digest-checked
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
| Authority | `revisions/<digest>/project.json` is authoritative. The root `project.json` is a replaceable copy. Derive manuscript, production and frame views from the published revision. Supplement committed analysis with the private analysis run and checkpoint stores. Rebuild `jobs/` from project-scoped SQLite receipts and available `results/<job>.json` metadata, including failures without a take. Media bytes remain independent. |
| Media identity | File name is the lowercase SHA-256 of the bytes. The server recomputes the digest before publishing and rejects a mismatch. Accept PNG, JPEG and WebP up to 25 MB, the existing image limit. |
| Snapshot format | An image record keeps `sha256`, `bytes` and `type`. A disk snapshot omits `src`. The server rejects a save whose referenced digests are not all present. |
| Compatibility | Existing snapshots with embedded data URLs still open. The next **Save revision** extracts supported raster images. Preserve existing SVG assets and takes byte for byte as embedded data URLs in the legacy snapshot format until explicitly replaced. Keep Drive links as links. Keep the legacy size limit and reject new SVG media uploads. vns/1 import and export stay unchanged. |
| Atomicity | Write media first, then the revision file, then publish in SQLite, then regenerate projections. An interrupted save leaves only unreferenced media or a stale projection. On startup and save, check for external edits before regenerating any projection. |

### Projection and recovery rules

Keep the last Studio-written digest for each path in SQLite. Before any refresh or deletion, compare the current bytes and presence with that baseline. Preserve unexpected additions, edits and deletions as conflicts for [Phase 9](PHASE-9.md), including files without a known baseline. Skip those paths and retain their baselines. Stage replacements, recheck before publishing and retain displaced bytes for conflict detection if an external writer races publication. Record the new digest only after a successful write.

For a standalone digest snapshot, **Restore project** must also accept its matching `media/` directory. Resolve only validated digest names, verify lengths, types and hashes, then import a new copy. Report missing or corrupt files before committing anything. A portable export needs no companion directory.

## Server routes

| Route | Purpose |
| --- | --- |
| `POST /api/projects/{key}/media/missing` | Reserve every required digest under a per-save token before checking availability. Return the token, expiry and missing digests. |
| `PUT /api/projects/{key}/media/{sha256}` | Require the live reservation token. Store image bytes idempotently. Verify digest, type and size. |
| `GET /api/projects/{key}/media/{sha256}` | Return bytes with the stored type. |
| `GET /api/projects/{key}/storage` | Revision count, media count, total bytes and unreferenced media. |
| `POST /api/projects/{key}/media/collect` | Delete only media outside all revisions and live reservations. Requires the current revision number. |

New projects need the media for their first save, so `POST /api/projects` uses the save token from the missing-media check under a new staging key. Keep the per-launch session, local-only binding and JSON content checks. Raise the snapshot limit only for the JSON, which now excludes images.

## Revision safety

- Stale revisions are rejected exactly as today. Uploading media never changes the current revision.
- Two tabs saving the same image upload it once. A failed media upload leaves the previous revision current.
- Use the same project lock for reservation, upload publication, collection and the final save. Under that lock, recheck the token, base revision and all digests, publish the revision in SQLite, then release its reservations. Collection rechecks every retained revision and live reservation under the lock before deletion, including deduplicated files. Renew during long uploads. Release on abort or expiry and require a fresh reservation before resuming.
- Projections never include credentials, launch tokens or provider settings.

## Acceptance checklist

- [ ] Save, reopen and save again a synthetic project with references, takes, alternate masters and decisions. Verify unchanged media is not re-uploaded and digests match.
- [ ] Open an existing embedded-image snapshot, save it, and confirm the new revision is image-free and renders identically.
- [ ] Interrupt between media write, revision write, publish and projection. Restart and verify the current revision opens and projections are regenerated.
- [ ] Reject a corrupted media file, a wrong digest, an unsupported type and a save that references missing media.
- [ ] Compare every [3C projection](PHASE-3.md) above with synthetic source records, including checkpoints, conflicts and reference needs. Rebuild a failed job with no take and a completed job with result metadata. Verify a stale root copy cannot change the published project.
- [ ] Edit a projected prompt externally before restart and before save. Verify both preserve the edit and report a conflict.
- [ ] Save and reopen the demo’s SVG reference and take without byte changes. Reject a new SVG upload. Restore a snapshot on an empty device with matching, absent and corrupt media.
- [ ] Run collection after deduplication, between upload and save, and during publication. Verify live reservations and old revisions survive, expired saves must reserve again and only abandoned unreferenced files are collectible.
- [ ] Test on Debian PRoot, at 320, 360, 390 and 412 CSS pixels, and offline after reload.
- [ ] Update the roadmap, README, START-HERE and TOOLS. Bump the service-worker cache. Run all repository checks with synthetic fixtures, verify CI and confirm the merged result on main before marking Phase 1B delivered.
