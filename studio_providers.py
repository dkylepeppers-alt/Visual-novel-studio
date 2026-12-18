"""Image providers for Studio renders.

Every provider reads one frame from an exported Studio project (vns/1 JSON),
checks it the same way, and keeps a private per-take receipt in a state
directory. Nothing leaves the machine unless the action is submit or retry.

To add a provider, subclass Provider, implement run(), and register an
instance in PROVIDERS. Reuse references() for validation and receipts() for
the take record so every provider refuses duplicate submissions the same way.
"""
import base64, csv, io, json, os, re, sys, time, uuid
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent/'.agents/skills/visual-novel-illustrator/scripts'))
import render_scene as engine
from frame_request import digest, require

RASTER = re.compile(r'data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)')
FORMATS = {'PNG': 'png', 'JPEG': 'jpg', 'WEBP': 'webp'}
TEXT_TO_IMAGE = 'bytedance/seedream-5.5/text-to-image'
EDIT = engine.MODEL  # bytedance/seedream-5.5/edit, the scene model


@dataclass
class Reference:
    asset: str
    slot: int
    role: str
    sha256: str
    mime: str
    raw: bytes

    @property
    def data_url(self):
        return 'data:'+self.mime+';base64,'+base64.b64encode(self.raw).decode()

    def record(self):
        return dict(asset=self.asset, slot=self.slot, role=self.role, sha256=self.sha256)


def find(project, frame_id):
    matches = [f for f in project['frames'] if f['id'] == frame_id]
    require(len(matches) == 1, 'Unknown or duplicate frame '+frame_id)
    return matches[0]


def embedded_images(project):
    # Studio embeds each digest once, visiting asset masters and takes before frames. Search them all.
    for a in project.get('assets') or []:
        yield a
        if isinstance(a.get('master'), dict):
            yield a['master']
        for take in a.get('takes') or []:
            if isinstance(take.get('image'), dict):
                yield take['image']
    for f in project.get('frames') or []:
        if isinstance(f.get('master'), dict):
            yield f['master']
        for t in f.get('takes') or []:
            if isinstance(t.get('image'), dict):
                yield t['image']


def references(project, frame, minimum=0):
    """Validate a frame and return its prompt and verified references in slot order."""
    require(frame.get('status') != 'archived' and not frame.get('sync_warning'),
            'Review frame status and bindings')
    prompt = frame.get('prompt')
    require(isinstance(prompt, str) and prompt.strip(), 'Missing prompt')
    inputs = frame['inputs']
    slots = list(range(1, len(inputs)+1))
    require(len(inputs) >= minimum, 'This provider needs at least %d reference(s)' % minimum)
    require([i['slot'] for i in inputs] == slots, 'Invalid slot order')
    require(sorted(set(map(int, re.findall(r'@image(\d+)', prompt)))) == slots, 'Tag mismatch')
    assets = {a['id']: a for a in project['assets']}
    refs = []
    for item in inputs:
        require(not re.search(r'expression|gaze|eyeline', item.get('role', '') or '', re.I),
                'Describe expression and gaze in the prompt, not as a reference')
        if item.get('previous'):
            # Phase 6. An earlier frame's selected take, verified by version and digest.
            prior, label = item['previous'], 'previous frame '+str(item['previous'].get('frame'))
            source = find(project, prior['frame'])
            target = find(project, frame['id'])
            require(project['frames'].index(source) < project['frames'].index(target),
                    'Continuity must come from an earlier frame')
            require(source.get('selected') == prior.get('version') and (source.get('master') or {}).get('sha256') == prior.get('digest'),
                    'Changed '+label+'. Attach continuity again in Studio')
            embedded = [x for x in embedded_images(project) if x.get('sha256') == prior['digest'] and RASTER.fullmatch(x.get('src') or '')]
            require(embedded, label+' needs an embedded PNG, JPEG or WebP image')
            asset, name = embedded[0], prior['frame']
        else:
            asset, name = assets.get(item['asset']), item['asset']
            require(asset, 'Unknown reference '+item['asset'])
        src = asset.get('src')
        if not src and asset.get('sha256'):
            src = next((x['src'] for x in embedded_images(project)
                        if x.get('sha256') == asset['sha256'] and x.get('src')), None)
        m = RASTER.fullmatch(src or '')
        require(m, 'Reference '+name+' needs an embedded PNG, JPEG or WebP image')
        raw = base64.b64decode(m[2], validate=True)
        h = sha256(raw).hexdigest()
        require(asset.get('sha256', h) == h, 'Reference changed '+name)
        with Image.open(io.BytesIO(raw)) as im:
            require(im.format in FORMATS, 'Unsupported reference '+name)
            mime = Image.MIME[im.format]
            im.verify()
        refs.append(Reference(name, item['slot'], item.get('role', '') or '', h, mime, raw))
    return prompt, refs


def receipt(state, frame_id, take):
    path = state/('take-'+frame_id+'-'+take+'.json')
    return path, (engine.read(path) if path.exists() else {})


def store(state, frame_id, take, raw):
    """Write one verified output beside the receipt, never overwriting."""
    with Image.open(io.BytesIO(raw)) as im:
        require(im.format in FORMATS, 'Unexpected result type')
        im.load()
        size, ext = im.size, FORMATS[im.format]
    target = state/('take-%s-%s-01.%s' % (frame_id, take, ext))
    with target.open('xb') as out:
        out.write(raw)
    return dict(file=target.name, sha256=sha256(raw).hexdigest(), size=size)


class Provider:
    name = ''
    actions = ('check', 'submit', 'retry')

    def run(self, project, frame_id, args):
        raise NotImplementedError


class SpicyAPI(Provider):
    """Seedream 5.5 Edit via SpicyAPI. Direct submission by default; quotes are optional."""
    name = 'spicy'
    actions = ('check', 'quote', 'submit', 'retry', 'resume')

    def run(self, project, frame_id, args):
        _, job = receipt(args.state, frame_id, args.take)
        # SpicyAPI receipts carry no provider field; any other owner means another service has this take.
        require(job.get('provider') in (None, self.name),
                'This take belongs to %s. Use a new take ID.' % job.get('provider'))
        files, manifest, assets = args.state/'files', args.state/'manifest.json', args.state/'asset-map.csv'
        if args.action in ('check', 'quote', 'submit'):
            frame = find(project, frame_id)
            _, refs = references(project, frame, minimum=1)
            files.mkdir(exist_ok=True)
            for r in refs:
                path = files/r.sha256
                if path.exists():
                    require(sha256(path.read_bytes()).hexdigest() == r.sha256, 'Corrupt cached reference')
                else:
                    path.write_bytes(r.raw)
            engine.save(manifest, [frame])
            with assets.open('w', newline='', encoding='utf-8') as out:
                w = csv.writer(out)
                w.writerow(['id', 'sha256'])
                w.writerows(sorted({(r.asset, r.sha256) for r in refs}))
        engine.run(SimpleNamespace(state=args.state, files=files, manifest=manifest, assets=assets,
                                      frame=frame_id, take=args.take, action=args.action,
                                      timeout=args.timeout, ceiling=args.ceiling))

    def inputs(self, paths, prompt):
        """Verify --input images in slot order. The prompt's @imageN tags must match them exactly."""
        slots = list(range(1, len(paths)+1))
        require(sorted(set(map(int, re.findall(r'@image(\d+)', prompt)))) == slots,
                'Tag mismatch: the prompt must use @image1..@image%d for %d input(s)' % (len(paths), len(paths)))
        refs = []
        for slot, p in zip(slots, paths):
            p = Path(p)
            require(p.is_file() and not p.is_symlink(), 'Missing input '+str(p))
            raw = p.read_bytes()
            with Image.open(io.BytesIO(raw)) as im:
                require(im.format in FORMATS, 'Unsupported input '+p.name)
                mime = Image.MIME[im.format]
                im.verify()
            h = sha256(raw).hexdigest()
            require(h not in [r.sha256 for r in refs], 'Repeated input '+p.name)
            refs.append(Reference(p.name, slot, '', h, mime, raw))
        return refs

    def upload(self, state, refs):
        """Upload verified inputs once per SHA-256, reusing unexpired entries in uploads.json."""
        cache_file = state/'uploads.json'
        cache = engine.read(cache_file) if cache_file.exists() else {}
        urls = []
        for r in refs:
            try:
                engine.fresh(cache[r.sha256])
            except (KeyError, ValueError):
                raw, mime, derived = engine.fit(r.raw, r.mime)
                cache[r.sha256] = engine.upload(raw, mime)
                if derived:
                    cache[r.sha256].update(uploaded_sha256=sha256(raw).hexdigest(), transcoded=derived)
                engine.save(cache_file, cache)
            urls.append(cache[r.sha256]['uri'])
        return urls

    def reference(self, asset_id, args):
        """Create a reference image with Seedream 5.5.

        From text alone with Text-to-Image, or from --input images in slot order with Edit
        (a wardrobe reference from its face master, for example). Writes
        ref-ASSET-TAKE-01.png beside its receipt. Add it in Studio under References.
        """
        path = args.state/('ref-%s-%s.json' % (asset_id, args.take))
        job = engine.read(path) if path.exists() else {}
        if job.get('taskId'):
            require(args.action == 'resume', 'Existing task. Use resume.')
            return engine.collect(job, path, args.timeout)
        if job.get('submission'):
            require(args.action == 'retry', 'Uncertain submission. Check provider records, then use --action retry')
        else:
            require(args.action in ('check', 'submit'), 'Reference generation supports check and submit')
            prompt = (args.prompt or '').strip()
            require(prompt, 'Describe the reference with --prompt')
            refs = self.inputs(getattr(args, 'input', None) or [], prompt)
            name = EDIT if refs else TEXT_TO_IMAGE
            fields = dict(prompt=prompt, aspect_ratio=args.aspect, resolution=args.resolution, output_format='png')
            if args.action == 'check':
                print('Ready', asset_id, args.take, name, args.aspect, args.resolution,
                      *['@image%d %s %s' % (r.slot, r.asset, r.sha256[:12]) for r in refs],
                      '· Nothing was sent. Use --action submit to generate.')
                return
            from jsonschema import Draft202012Validator
            models = engine.api('models?includeSchema=1&search=seedream')['items']
            model, = [m for m in models if m['model'] == name and m.get('enabled') is True
                      and m.get('available') is True]
            if refs:
                fields['image_urls'] = self.upload(args.state, refs)
            body = dict(model=name, input=fields)
            Draft202012Validator(model['inputSchema']).validate(body['input'])
            job = dict(kind='reference', asset=asset_id, take=args.take, body=body, submission=body,
                       inputs=[dict(slot=r.slot, file=r.asset, sha256=r.sha256) for r in refs],
                       request_sha256=digest(body), idem='vn-'+uuid.uuid4().hex, submitted_at=time.time())
            engine.save(path, job)
        engine.dispatch(job, path, args.timeout)


class OpenAICompatible(Provider):
    """POST model, prompt, n and input_references; expects data[0].url or data[0].b64_json."""

    def __init__(self, name, key_env, url=None, url_env=None):
        self.name, self.key_env, self.url, self.url_env = name, key_env, url, url_env

    def body(self, project, frame_id, model):
        prompt, refs = references(project, find(project, frame_id))
        body = dict(model=model, prompt=prompt, n=1)
        if refs:
            body['input_references'] = [r.data_url for r in refs]
        return body, refs

    def run(self, project, frame_id, args):
        require(args.action in self.actions, self.name+' supports '+', '.join(self.actions))
        path, job = receipt(args.state, frame_id, args.take)
        require(not job or job.get('provider') == self.name,
                'This take belongs to %s. Use a new take ID.' % (job.get('provider') or 'spicy'))
        require(not job.get('outputs'), 'Take already downloaded. Use a new take ID.')
        url = self.url or os.environ.get(self.url_env or '')
        response = path.with_suffix('.response.json')
        if job.get('request_sha256'):
            require(args.action == 'retry', 'Uncertain submission. Check provider records, then use --action retry')
            # A retry goes only to the service that received the original request.
            require(job.get('endpoint') and job['endpoint'] == url,
                    'Endpoint differs from the original submission. Use a new take ID.')
            body, _ = self.body(project, frame_id, job['model'])
            require(digest(body) == job['request_sha256'], 'Project changed since the uncertain submission')
        else:
            require(args.action != 'retry', 'No saved submission')
            require(args.model, 'Supply --model')
            body, refs = self.body(project, frame_id, args.model)
            print(self.name, args.model, frame_id, args.take, len(refs), 'references')
            if args.action == 'check':
                print('Nothing was sent. Use --action submit to render.')
                return
            require(url, 'Set '+str(self.url_env))
            job = dict(provider=self.name, endpoint=url, frame=frame_id, take=args.take, model=args.model,
                       refs=[r.record() for r in refs], prompt=body['prompt'],
                       request_sha256=digest(body), submitted_at=time.time())
            engine.save(path, job)
        if response.exists():
            # Generation already succeeded; only the download failed. Never pay for it again.
            result = response.read_bytes()
        else:
            token = os.environ.get(self.key_env)
            require(token, 'Set '+self.key_env)
            result = engine.transfer(url, 'POST', json.dumps(body).encode(),
                                     {'Authorization': 'Bearer '+token, 'Content-Type': 'application/json'},
                                     args.timeout)
            response.write_bytes(result)
        item = json.loads(result)['data'][0]
        raw = (base64.b64decode(item['b64_json'], validate=True) if item.get('b64_json')
               else engine.transfer(item['url'], timeout=args.timeout))
        job.update(outputs=[store(args.state, frame_id, args.take, raw)], review='pending')
        engine.save(path, job)
        print('Downloaded for review:', job['outputs'])


PROVIDERS = {p.name: p for p in [
    SpicyAPI(),
    OpenAICompatible('nano', 'NANOGPT_API_KEY', url='https://nano-gpt.com/api/v1/images'),
    OpenAICompatible('custom', 'STUDIO_API_KEY', url_env='STUDIO_ENDPOINT'),
]}
# The browser's Settings preference names, used when --provider is omitted.
PREFERENCES = {'SpicyAPI': 'spicy', 'NanoGPT': 'nano', 'Custom': 'custom'}
