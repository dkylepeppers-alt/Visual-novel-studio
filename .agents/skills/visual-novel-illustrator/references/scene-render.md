# Seedream scene edits through SpicyAPI

Use only for a requested render or quote. Prompt drafting, project sync, file arrival and historical receipts never authorize a paid call. For a quote alone stop after quoting. Use the bundled client and current authenticated model schema. Use seedream-spicyapi if installed for provider details. Without a transport, prepare locally and state what remains. Never forward credentials to a model, store tokens in projects or send Authorization to storage links.

## Run locally on Linux or Termux

Use Python 3.10+, Pillow and jsonschema. The API key comes only from SPICYAPI_API_KEY. From the directory with scene-manifest.json and asset-map.csv, set VN_TOOLS to the trusted scripts directory, FILES to the private folder of originals named by their verified SHA-256, and STATE to a private local directory unique to this project and API account. Never import external state or use a shared project as STATE. Set FRAME and TAKE to simple IDs. Keep the same take ID through recovery. Confirm source, prompt, roles and authorization before using the network. The default action is an offline check that uploads nothing.

```sh
python3 "$VN_TOOLS/render_scene.py" "$FRAME" "$TAKE" --state "$STATE" --files "$FILES"
```

For an authorized render, submit directly. This uploads missing references and creates the task. The held amount is printed and saved in the receipt. Spend caps on the API key bound the cost.

```sh
python3 "$VN_TOOLS/render_scene.py" "$FRAME" "$TAKE" --state "$STATE" --files "$FILES" --action submit
```

Quoting is optional and off by default. Use it when the user asks for a price first or sets a per-task limit: run `--action quote`, report the price and expiry, then submit within five minutes with `--ceiling "$AUTHORIZED_MAX_USD"` to bind the task to that quote. From an exported Studio project, `studio_render.py --project` in the Studio checkout does the same without unpacking.

After a timeout with a known task, resume polling and downloading. This command cannot submit.

```sh
python3 "$VN_TOOLS/render_scene.py" "$FRAME" "$TAKE" --state "$STATE" --action resume
```

After an uncertain submit without a task ID, check provider records first. Only when the original authorization still applies, use --action retry with the same account, state, frame and take, plus the same ceiling if the original was quoted. This sends the identical saved body and key. Never use a new take to resolve an ambiguous submission. For a definitive rejection preserve the receipt, correct the cause and submit again with a new take. A new intended render requires a new take. Avoid concurrent runners in the same state directory. State holds request text and temporary URIs. Keep it private. Inspect aspect_ok and every downloaded frame before registration.

## Prepare one take

1. Reconcile the live prompt and notes with the project. Resolve drift, missing text and binding conflicts at the current frame before sending. Keep the primary face in slot one. Use the actual inputs array in slot order, never the asset pool. Review every subject’s expression and gaze as text only. Verify the original bytes against asset-map.csv before upload. Reuse an account-local committed URI by SHA-256 only until expiresAt. If expired or unavailable, renew only the affected authorized upload, and re-quote if a quote is in use. Keep the cache private and outside the shared repository.
2. For reference-guided scene edits use bytedance/seedream-5.5/edit, 16:9, 3k, PNG, subject to the current account schema. Check enabled model, input fields and image count against GET /api/v1/models. The bundled client implements this preset only. For other settings route to a compatible configured client. If unsupported, report the mismatch. Never silently lower resolution. Other shot types and explicit overrides require their own validated settings.
3. To assemble the request offline, use Python 3.10+ with a private cache JSON keyed by verified lowercase SHA-256. Each value has uri and expiresAt from the upload commit. The helper never contacts a provider. Keep output private. Substitute the actual frame ID.

```sh
umask 077
python3 scripts/frame_request.py scene-manifest.json asset-map.csv cache.json FRAME_ID > planned.json
```

## Optional quote and submit

Quoting is optional; createTask needs only model and input. Use the steps below when the user asks for a price first or a per-task limit.

Use https://api.spicyapi.ai with bearer authentication from the runtime secret store. POST only planned.json's body to /api/v1/jobs/quote. Save its original request_sha256 beside the returned quote data object as {"request_sha256":"…","quote":{"quoteId":"…","estimatedCost":"…","expiresAt":"…","maxCharge":"…"}}. Never derive the original hash from a changed prompt. Check expiry and price against the user’s authorized amount and remaining batch budget, including outstanding jobs. A previous quote is never a standing price.

```sh
python3 scripts/frame_request.py scene-manifest.json asset-map.csv cache.json FRAME_ID --receipt receipt.json --ceiling "$AUTHORIZED_MAX_USD" > bound.json
```

Before sending, confirm the same live prompt, settings and ordered files. Persist the exact bound body and one unique Idempotency-Key per new job, e.g. vn-PROJECT-FRAME-TAKE-UUID. POST only bound.json's body to /api/v1/jobs/createTask with that header and the same account/key. Send quoteId and the exact estimatedCost string as expectedCost. Never send the helper envelope. Persist taskId immediately. For an uncertain submission retry only the identical saved request and key. If a quoted request was rejected with 40901 (stale or changed quote), refresh the quote and check authorization again rather than stripping quoteId from that request. Without a quote, send model and input only and record the estimatedCost returned by createTask.

## Recover and record

Poll GET /api/v1/jobs/recordInfo?taskId=… with increasing delay from 2 to 15 seconds. Stop waiting after 600 seconds or the provider deadline. Resume by task ID without a second paid submission. On failure preserve the error and continue independent authorized work. On success wait for a ready asset and download without bearer headers. Verify the PNG decodes, dimensions, aspect and SHA-256. Keep it as a separate take pending review. Never replace the selected master automatically.

Keep a private receipt per task with project, frame, take, schema/model, prompt hash, ordered asset IDs, roles and hashes, settings, idempotency key, quote ID, estimate, task ID, status, timestamps, output hash and durable file ID. Record final cost only when settled. Keep expiring URLs out of durable project records. Historical tasks lacking original request data remain historical. Never resubmit them to fill missing metadata.

Provider documentation: https://docs.spicyapi.ai/docs/quotes-and-compatibility, https://docs.spicyapi.ai/docs/tasks and https://docs.spicyapi.ai/docs/retention.
