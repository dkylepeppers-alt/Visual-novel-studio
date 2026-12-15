"""Check, submit or resume one reference-guided scene.

The default action is an offline check: nothing is uploaded or charged.
--action submit uploads the references and creates the task directly.
Quoting is optional: run --action quote first and pass --ceiling on submit
to bind the task to that quote and an authorized maximum.
"""
import argparse
import contextlib
import csv
import fcntl
import io
import json
import os
import re
import sys
import time
import uuid
from hashlib import sha256
from pathlib import Path
from urllib import request, parse, error

from frame_request import MODEL, bind, digest, fresh, prepare, require


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def transfer(url, method='GET', payload=None, headers=None, timeout=120):
    u = parse.urlsplit(url)
    require(u.scheme == 'https' and u.hostname and not u.username, 'Expected HTTPS')
    req = request.Request(url, data=payload, headers=headers or {}, method=method)
    with request.build_opener(NoRedirect()).open(req, timeout=timeout) as stream:
        data = stream.read(100_000_001)
    require(len(data) <= 100_000_000, 'Unexpected response size')
    return data


def api(path, body=None, idem=None, timeout=120):
    key = os.environ.get('SPICYAPI_API_KEY')
    require(key, 'Set SPICYAPI_API_KEY in the local environment')
    headers = {'Authorization': 'Bearer ' + key, 'Accept': 'application/json'}
    payload = None
    if idem:
        headers['Idempotency-Key'] = idem
    if body is not None:
        payload = json.dumps(body, ensure_ascii=False).encode()
        headers['Content-Type'] = 'application/json'
    result = json.loads(transfer('https://api.spicyapi.ai/api/v1/' + path,
                                 'POST' if payload else 'GET', payload, headers, timeout))
    return result.get('data', result)


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def save(path, value):
    temp = path.with_suffix('.tmp')
    with temp.open('w', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    temp.replace(path)


UPLOAD_LIMIT = 10 * 1000 * 1000  # SpicyAPI rejects larger files: "File exceeds the 10 MB limit"


def fit(raw, mime, limit=UPLOAD_LIMIT):
    """Return bytes within the upload limit. Oversized references become a high-quality
    JPEG at full resolution, then are scaled down only if that is still too large."""
    if len(raw) <= limit:
        return raw, mime, None
    from PIL import Image
    with Image.open(io.BytesIO(raw)) as im:
        im = im.convert('RGB')
        scale = 1.0
        while True:
            size = (max(1, round(im.width*scale)), max(1, round(im.height*scale)))
            frame = im if scale == 1.0 else im.resize(size, Image.LANCZOS)
            for quality in (95, 90):
                out = io.BytesIO()
                frame.save(out, 'JPEG', quality=quality, optimize=True)
                if out.tell() <= limit:
                    return out.getvalue(), 'image/jpeg', 'jpeg q%d %dx%d' % (quality, *size)
            scale *= 0.85
            require(scale > 0.2, 'Reference cannot fit the upload limit')


def upload(raw, mime):
    ticket = api('common/upload-url', {'contentType': mime, 'bytes': len(raw)})
    fid = ticket['fileId']
    require(re.fullmatch('fil_[A-Za-z0-9_-]+', fid) and ticket.get('method', 'PUT') == 'PUT',
            'Invalid upload ticket')
    headers = ticket.get('headers') or {}
    require(not any(k.lower() in ('authorization', 'cookie', 'proxy-authorization')
                    for k in headers), 'Unexpected storage credentials')
    transfer(ticket['uploadUrl'], 'PUT', raw, headers, 600)
    info = api('files/' + fid + '/commit', {})
    require(info['uri'] == 'spicy://f/' + fid, 'Commit mismatch')
    fresh(info)
    return {'uri': info['uri'], 'expiresAt': info['expiresAt']}


def plan(args, offline=False):
    from PIL import Image
    from jsonschema import Draft202012Validator
    frame, = [f for f in read(args.manifest) if f['id'] == args.frame]
    with open(args.assets, encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    assets = {a['id']: a for a in rows}
    require(len(assets) == len(rows), 'Duplicate asset IDs')
    cache_file = args.state / 'uploads.json'
    cache = read(cache_file) if cache_file.exists() else {}
    refs, pending, trial = [], {}, {}
    for item in frame['inputs']:
        asset = assets[item['asset']]
        sha = asset['sha256']
        require(re.fullmatch('[0-9a-f]{64}', sha), 'Invalid asset digest')
        refs.append(dict(item, sha256=sha))
        try:
            fresh(cache[sha])
            trial[sha] = cache[sha]
        except (KeyError, ValueError):
            path = args.files / sha
            require(not path.is_symlink() and path.is_file(), 'Missing verified file ' + sha)
            raw = path.read_bytes()
            require(sha256(raw).hexdigest() == sha, 'Reference hash mismatch')
            with Image.open(io.BytesIO(raw)) as im:
                mime = Image.MIME[im.format]
                im.verify()
            pending[sha] = fit(raw, mime)
            trial[sha] = dict(uri='spicy://f/fil_' + sha, expiresAt='9999-01-01T00:00:00Z')
    preview = prepare(frame, assets, trial)
    if offline:
        return preview, refs
    records = api('models?includeSchema=1&search=seedream')['items']
    model, = [m for m in records if m['model'] == MODEL and m.get('enabled') is True
              and m.get('available') is True]
    validator = Draft202012Validator(model['inputSchema'])
    fields = preview['input']
    for k in ('resolution', 'aspect_ratio', 'output_format'):
        choices = model['inputSchema'].get('properties', {}).get(k, {}).get('enum')
        require(not choices or fields[k] in choices, 'Unsupported setting ' + k)
    for sha, (raw, mime, derived) in pending.items():
        cache[sha] = upload(raw, mime)
        if derived:
            # The original stays the reference of record; note exactly what was sent.
            cache[sha].update(uploaded_sha256=sha256(raw).hexdigest(), transcoded=derived)
        save(cache_file, cache)
    body = prepare(frame, assets, cache)
    validator.validate(body['input'])
    return body, refs


def collect(job, path, timeout):
    from PIL import Image
    end = time.monotonic() + timeout
    delay = 2
    while time.monotonic() < end:
        try:
            t = api('jobs/recordInfo?' + parse.urlencode({'taskId': job['taskId']}),
                    timeout=min(60, max(1, end - time.monotonic())))
        except error.HTTPError as e:
            if e.code != 429:
                raise
            t = None
        if t:
            require(t.get('taskId', job['taskId']) == job['taskId'], 'Wrong task')
            job['state'] = t['state']
            if t.get('settled') is True:
                job['settled_cost'] = t.get('cost')
            save(path, job)
            require(t['state'] not in ('failed', 'expired', 'canceled'),
                    'Task ended: ' + t['state'])
            results = (t.get('output') or {}).get('assets') or []
            if t['state'] == 'succeeded' and results and not any(x.get('pending') for x in results):
                outputs = []
                for i, asset in enumerate(results, 1):
                    require(asset.get('url'), 'Output unavailable')
                    raw = transfer(asset['url'], timeout=600)
                    with Image.open(io.BytesIO(raw)) as im:
                        require(im.format == 'PNG', 'Unexpected result type')
                        im.load()
                        size = im.size
                    target = path.with_name(path.stem + '-%02d.png' % i)
                    h = sha256(raw).hexdigest()
                    if target.exists():
                        require(sha256(target.read_bytes()).hexdigest() == h, 'Output collision')
                    else:
                        with target.open('xb') as stream:
                            stream.write(raw)
                    w, hgt = map(int, job.get('submission', {}).get('input', {})
                                 .get('aspect_ratio', '16:9').split(':'))
                    outputs.append(dict(file=target.name, sha256=h, size=size,
                                        aspect_ok=abs(size[0]/size[1]-w/hgt) < 0.02))
                job.update(outputs=outputs, review='pending')
                save(path, job)
                print('Downloaded for review:', outputs)
                return
        time.sleep(min(delay, max(0, end - time.monotonic())))
        delay = min(15, delay * 1.5)
    raise TimeoutError('Wait ended. Resume by take, never resubmit.')


def run(args):
    path = args.state / ('take-' + args.frame + '-' + args.take + '.json')
    job = read(path) if path.exists() else {}
    if job.get('taskId'):
        require(args.action == 'resume', 'Existing task. Use resume.')
        return collect(job, path, args.timeout)
    if job.get('submission'):
        require(args.action == 'retry', 'Uncertain submission. Reconcile first or retry the same request.')
        if 'quoteId' in job['submission']:
            require(args.ceiling, 'Retry of a quoted submission requires the authorized ceiling')
            from decimal import Decimal
            require(Decimal(job['quote'].get('maxCharge', job['quote']['estimatedCost'])) <=
                    Decimal(args.ceiling), 'Above retry ceiling')
    else:
        require(args.action in ('check', 'quote', 'submit'), 'No saved submission')
        if args.action == 'check':
            body, refs = plan(args, offline=True)
            print('Ready', args.frame, args.take, MODEL, len(refs), 'references.',
                  'Nothing was uploaded. Use --action submit to render.')
            return
        body, refs = plan(args)
        if args.action == 'quote':
            q = api('jobs/quote', body)
            fresh(q)
            job = dict(frame=args.frame, take=args.take, refs=refs, body=body,
                       request_sha256=digest(body), quote=q, quoted_at=time.time())
            save(path, job)
            print('Quoted USD', q['estimatedCost'], 'expires', q['expiresAt'])
            return
        if args.ceiling:
            # Optional quote gate: only when an authorized maximum is supplied.
            require(job.get('quote'), 'A ceiling binds to a saved quote. Run --action quote first.')
            require(job['refs'] == refs, 'Reference mapping changed. Re-quote.')
            bound = bind(body, job, args.ceiling)
        else:
            bound = body
        job.update(frame=args.frame, take=args.take, refs=refs, body=body,
                   request_sha256=digest(body), submission=bound,
                   idem='vn-' + uuid.uuid4().hex, submitted_at=time.time())
        save(path, job)
    dispatch(job, path, args.timeout)


def dispatch(job, path, timeout):
    """Create the saved submission with its saved idempotency key, then collect the output."""
    task = api('jobs/createTask', job['submission'], job['idem'])
    require(task.get('taskId'), 'Submission uncertain')
    job['taskId'] = task['taskId']
    job['held_cost'] = task.get('estimatedCost')
    save(path, job)
    print('Task', job['taskId'], 'held USD', job['held_cost'], flush=True)
    collect(job, path, timeout)


@contextlib.contextmanager
def locked(state):
    state.mkdir(parents=True, exist_ok=True)
    with (state / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('frame')
    p.add_argument('take')
    p.add_argument('--action', choices=['check','quote','submit','retry','resume'], default='check')
    p.add_argument('--ceiling', help='Optional. Bind the submission to a saved quote and this maximum in USD')
    p.add_argument('--timeout', type=int, default=600)
    p.add_argument('--state', type=Path, required=True)
    p.add_argument('--files', type=Path)
    p.add_argument('--manifest', default='scene-manifest.json')
    p.add_argument('--assets', default='asset-map.csv')
    a = p.parse_args()
    for label in (a.frame, a.take):
        require(re.fullmatch('[A-Za-z0-9_]+', label), 'Use a simple frame or take ID')
    require(a.timeout > 0, 'Positive timeout required')
    if a.action in ('check','quote','submit'):
        require(a.files, 'Supply a verified reference directory')
    with locked(a.state):
        run(a)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, TimeoutError) as exc:
        print(str(exc) if type(exc) in (ValueError, TimeoutError) else 'Invalid data', file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        sys.exit('Stopped: ' + type(exc).__name__ + ' ' + str(getattr(exc, 'code', '')))
