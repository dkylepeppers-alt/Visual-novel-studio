"""Provider layer test. Mock transport only, synthetic project, no credentials."""
import base64, io, json, os, subprocess, sys, tempfile, unittest
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
import studio_providers as sp


def png(color):
    buf = io.BytesIO()
    Image.new('RGB', (32, 18), color).save(buf, 'PNG')
    return buf.getvalue()


REF = png('red')
PROJECT = dict(format='vns/1', title='Test', manuscript='One.', provider='SpicyAPI', queue=[],
               assets=[dict(id='R1', label='Lead', sha256=sp.sha256(REF).hexdigest(),
                            src='data:image/png;base64,'+base64.b64encode(REF).decode())],
               frames=[dict(id='F001', title='One', source_lines=[1, 1], takes=[], master=None, notes='',
                            inputs=[dict(asset='R1', slot=1, role='Identity')],
                            prompt='@image1 is Mara. She smiles, eyes on the window.')])


class ProviderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def args(self, **kw):
        base = dict(state=self.state, take='v1', action='check', model='m', ceiling=None, timeout=2)
        return SimpleNamespace(**dict(base, **kw))

    def test_cli_check_uses_project_preference_offline(self):
        path = self.state/'p.studio.json'
        path.write_text(json.dumps(PROJECT))
        env = {k: v for k, v in os.environ.items() if not k.endswith('_API_KEY')}
        out = subprocess.run([sys.executable, root/'studio_render.py', 'F001', 'v1', '--project', path,
                              '--state', self.state/'s'], capture_output=True, text=True, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('Provider spicy', out.stderr)
        self.assertIn('Nothing was uploaded', out.stdout)

    def test_reference_cli_accepts_hyphenated_asset_ids(self):
        run = lambda asset, take: subprocess.run([sys.executable, root/'studio_render.py', 'reference', asset, take,
                                                  '--state', self.state/'r', '--prompt', 'A grey harbour'],
                                                 capture_output=True, text=True)
        self.assertEqual(run('C01-F', 'v1').returncode, 0)
        self.assertEqual(run('R6830bf82-8b41-40f1', 'v1').returncode, 0)
        self.assertNotEqual(run('C01-F', 'v-1').returncode, 0)
        self.assertNotEqual(run('../x', 'v1').returncode, 0)

    def test_validation(self):
        bad = json.loads(json.dumps(PROJECT))
        bad['frames'][0]['prompt'] = 'No tags'
        with self.assertRaises(ValueError):
            sp.references(bad, bad['frames'][0])
        bad = json.loads(json.dumps(PROJECT))
        bad['assets'][0]['sha256'] = '0'*64
        with self.assertRaises(ValueError):
            sp.references(bad, bad['frames'][0])

    def test_shared_asset_bytes(self):
        import studio
        project = json.loads(json.dumps(PROJECT))
        project['assets'].append(dict(id='R2',sha256=project['assets'][0]['sha256']))
        project['frames'][0]['inputs'][0]['asset']='R2'
        _, refs = sp.references(project,project['frames'][0])
        self.assertEqual(refs[0].raw,REF)
        folder = self.state/'unpacked'
        studio.unpack(project,folder)
        self.assertIn('R2,'+sha256(REF).hexdigest(),(folder/'asset-map.csv').read_text())

    def test_previous_frame_input(self):
        # Phase 6. An earlier frame's selected take is sent last, verified by version and digest.
        prior = png('blue')
        image = dict(sha256=sp.sha256(prior).hexdigest(), type='image/png',
                     src='data:image/png;base64,'+base64.b64encode(prior).decode())
        q = json.loads(json.dumps(PROJECT))
        q['frames'].insert(0, dict(id='F000', title='Zero', source_lines=[1, 1], notes='', inputs=[], prompt='',
                                   takes=[dict(version='v2', image=image)], master=image, selected='v2'))
        f = q['frames'][1]
        f['inputs'].append(dict(previous=dict(frame='F000', version='v2', digest=image['sha256']), slot=2, role='Continuity'))
        f['prompt'] = '@image1 is Mara. @image2 keeps the lamp where it was.'
        prompt, refs = sp.references(q, f)
        self.assertEqual([r.asset for r in refs], ['R1', 'F000'])
        self.assertEqual(refs[1].raw, prior)
        q['assets'][0]['takes'] = [dict(image=image.copy())]
        del image['src']
        self.assertEqual(sp.references(q, f)[1][1].raw, prior)
        q['frames'].reverse()
        with self.assertRaisesRegex(ValueError, 'earlier frame'):
            sp.references(q, f)
        q['frames'].reverse()
        q['frames'][0]['selected'] = 'v1'
        with self.assertRaisesRegex(ValueError, 'Changed previous frame F000'):
            sp.references(q, f)
        q['frames'][0]['selected'] = 'v2'
        f['inputs'][1]['role'] = 'Gaze'
        with self.assertRaisesRegex(ValueError, 'not as a reference'):
            sp.references(q, f)

    def test_spicy_direct_submit(self):
        sent = []

        def fake(url, method='GET', payload=None, headers=None, timeout=120):
            if url.startswith('https://storage.invalid/'):
                return png('blue') if method == 'GET' else b''
            name = url.split('?')[0].split('/')[-1]
            if name == 'createTask':
                sent.append(json.loads(payload))
            return json.dumps(dict(data={
                'models': dict(items=[dict(model=sp.engine.MODEL, enabled=True, available=True, inputSchema={})]),
                'upload-url': dict(uploadUrl='https://storage.invalid/u', fileId='fil_9'),
                'commit': dict(uri='spicy://f/fil_9', expiresAt='2099-01-01T00:00:00Z'),
                'createTask': dict(taskId='t1'),
                'recordInfo': dict(state='succeeded', output=dict(assets=[dict(url='https://storage.invalid/o')])),
            }[name])).encode()

        with patch.dict(os.environ, SPICYAPI_API_KEY='x'), patch.object(sp.engine, 'transfer', fake):
            sp.PROVIDERS['spicy'].run(PROJECT, 'F001', self.args(action='submit'))
        self.assertEqual(len(sent), 1)
        self.assertNotIn('quoteId', sent[0])
        self.assertTrue((self.state/'take-F001-v1-01.png').exists())

    def test_openai_compatible_submit_retry_and_no_duplicate(self):
        sent = []
        out = png('green')

        def fake(url, method='GET', payload=None, headers=None, timeout=120):
            self.assertEqual(headers['Authorization'], 'Bearer k')
            sent.append(json.loads(payload))
            if len(sent) == 1:
                raise TimeoutError()
            return json.dumps(dict(data=[dict(b64_json=base64.b64encode(out).decode())])).encode()

        custom = sp.PROVIDERS['custom']
        with patch.dict(os.environ, STUDIO_API_KEY='k', STUDIO_ENDPOINT='https://images.invalid/v1'), \
                patch.object(sp.engine, 'transfer', fake):
            custom.run(PROJECT, 'F001', self.args(action='check'))
            self.assertEqual(sent, [])
            with self.assertRaises(TimeoutError):
                custom.run(PROJECT, 'F001', self.args(action='submit'))
            with self.assertRaises(ValueError):
                custom.run(PROJECT, 'F001', self.args(action='submit'))
            changed = json.loads(json.dumps(PROJECT))
            changed['frames'][0]['prompt'] += ' Rain.'
            with self.assertRaises(ValueError):
                custom.run(changed, 'F001', self.args(action='retry'))
            custom.run(PROJECT, 'F001', self.args(action='retry', model=None))
            with self.assertRaises(ValueError):
                custom.run(PROJECT, 'F001', self.args(action='retry'))
        self.assertEqual(sent[0], sent[1])
        self.assertEqual(sent[0]['input_references'], [PROJECT['assets'][0]['src']])
        self.assertEqual((self.state/'take-F001-v1-01.png').read_bytes(), out)
        receipt = json.loads((self.state/'take-F001-v1.json').read_text())
        self.assertEqual(receipt['review'], 'pending')
        self.assertNotIn('input_references', json.dumps(receipt))


    def test_receipts_stay_with_their_provider_and_endpoint(self):
        posts, timeouts = [], []
        out = png('white')

        def fake(url, method='GET', payload=None, headers=None, timeout=120):
            timeouts.append(timeout)
            if method == 'POST':
                posts.append(url)
                return json.dumps(dict(data=[dict(url='https://files.invalid/o.png')])).encode()
            if len(timeouts) == 2:
                raise TimeoutError()  # generation succeeded, download lost
            return out

        custom, nano, spicy = (sp.PROVIDERS[k] for k in ('custom', 'nano', 'spicy'))
        env = dict(STUDIO_API_KEY='k', NANOGPT_API_KEY='k', SPICYAPI_API_KEY='k',
                   STUDIO_ENDPOINT='https://images.invalid/v1')
        with patch.dict(os.environ, env), patch.object(sp.engine, 'transfer', fake):
            with self.assertRaises(TimeoutError):
                custom.run(PROJECT, 'F001', self.args(action='submit', timeout=7))
            for other in (nano, spicy):
                with self.assertRaises(ValueError):
                    other.run(PROJECT, 'F001', self.args(action='retry' if other is nano else 'submit'))
            with patch.dict(os.environ, STUDIO_ENDPOINT='https://elsewhere.invalid/v1'):
                with self.assertRaises(ValueError):
                    custom.run(PROJECT, 'F001', self.args(action='retry'))
            custom.run(PROJECT, 'F001', self.args(action='retry', timeout=7))
        self.assertEqual(posts, ['https://images.invalid/v1'])
        self.assertEqual(set(timeouts), {7})
        self.assertEqual((self.state/'take-F001-v1-01.png').read_bytes(), out)

    def test_spicy_reference_from_text(self):
        portrait = io.BytesIO()
        Image.new('RGB', (36, 48), 'gray').save(portrait, 'PNG')
        sent, polls = [], []

        def fake(url, method='GET', payload=None, headers=None, timeout=120):
            if url.startswith('https://storage.invalid/'):
                return portrait.getvalue()
            name = url.split('?')[0].split('/')[-1]
            if name == 'createTask':
                sent.append((headers['Idempotency-Key'], json.loads(payload)))
            if name == 'recordInfo':
                polls.append(1)
                if len(polls) == 1:
                    raise TimeoutError()
            return json.dumps(dict(data={
                'models': dict(items=[dict(model=sp.TEXT_TO_IMAGE, enabled=True, available=True,
                                           inputSchema={'type': 'object', 'required': ['prompt']})]),
                'createTask': dict(taskId='t2', estimatedCost='0.035'),
                'recordInfo': dict(state='succeeded', output=dict(assets=[dict(url='https://storage.invalid/r')])),
            }[name])).encode()

        spicy = sp.PROVIDERS['spicy']
        args = lambda action: SimpleNamespace(state=self.state, take='v1', action=action, prompt='Ilse, 40s, grey coat',
                                              aspect='3:4', resolution='2k', timeout=2)
        with patch.dict(os.environ, SPICYAPI_API_KEY='x'), patch.object(sp.engine, 'transfer', fake):
            spicy.reference('ILSE', args('check'))
            self.assertEqual(sent, [])
            with self.assertRaises(TimeoutError):
                spicy.reference('ILSE', args('submit'))
            with self.assertRaises(ValueError):
                spicy.reference('ILSE', args('submit'))
            spicy.reference('ILSE', args('resume'))
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][1]['model'], sp.TEXT_TO_IMAGE)
        self.assertEqual(sent[0][1]['input']['aspect_ratio'], '3:4')
        receipt = json.loads((self.state/'ref-ILSE-v1.json').read_text())
        self.assertEqual(receipt['held_cost'], '0.035')
        self.assertTrue(receipt['outputs'][0]['aspect_ok'])
        self.assertTrue((self.state/'ref-ILSE-v1-01.png').exists())

    def test_spicy_reference_from_input_uses_edit(self):
        (self.state/'in').mkdir()
        face = self.state/'in'/'face.png'
        face.write_bytes(png('red'))
        sent, puts = [], []

        def fake(url, method='GET', payload=None, headers=None, timeout=120):
            if url.startswith('https://storage.invalid/'):
                if method == 'PUT':
                    puts.append(payload)
                    return b''
                return png('blue')
            name = url.split('?')[0].split('/')[-1]
            if name == 'createTask':
                sent.append(json.loads(payload))
            return json.dumps(dict(data={
                'models': dict(items=[dict(model=sp.EDIT, enabled=True, available=True,
                                           inputSchema={'type': 'object', 'required': ['prompt', 'image_urls']})]),
                'upload-url': dict(uploadUrl='https://storage.invalid/u', fileId='fil_7'),
                'commit': dict(uri='spicy://f/fil_7', expiresAt='2099-01-01T00:00:00Z'),
                'createTask': dict(taskId='t3', estimatedCost='0.05'),
                'recordInfo': dict(state='succeeded', output=dict(assets=[dict(url='https://storage.invalid/r')])),
            }[name])).encode()

        spicy = sp.PROVIDERS['spicy']
        args = lambda take, prompt, inputs, action='submit': SimpleNamespace(
            state=self.state, take=take, action=action, prompt=prompt, input=inputs,
            aspect='3:4', resolution='2k', timeout=2)
        with patch.dict(os.environ, SPICYAPI_API_KEY='x'), patch.object(sp.engine, 'transfer', fake):
            for bad in (args('v1', 'No tag', [face]), args('v1', '@image1 and @image2', [face]),
                        args('v1', 'Use @image1', [face, face]), args('v1', 'Use @image1', [face.with_name('none.png')])):
                with self.assertRaises(ValueError):
                    spicy.reference('C01-W1', bad)
            spicy.reference('C01-W1', args('v1', 'Use @image1 for her face. Knees-up.', [face], 'check'))
            self.assertEqual((sent, puts), ([], []))
            spicy.reference('C01-W1', args('v1', 'Use @image1 for her face. Knees-up.', [face]))
            spicy.reference('C01-W2', args('v1', 'Use @image1 for her face. Croft dress.', [face]))
        self.assertEqual(len(puts), 1)  # the face is uploaded once and reused
        self.assertEqual([b['model'] for b in sent], [sp.EDIT, sp.EDIT])
        self.assertEqual(sent[0]['input']['image_urls'], ['spicy://f/fil_7'])
        receipt = json.loads((self.state/'ref-C01-W1-v1.json').read_text())
        self.assertEqual(receipt['inputs'], [dict(slot=1, file='face.png', sha256=sha256(face.read_bytes()).hexdigest())])
        self.assertTrue((self.state/'ref-C01-W1-v1-01.png').exists())

    def test_text_reference_rejects_image_tags(self):
        with self.assertRaises(ValueError):
            sp.PROVIDERS['spicy'].reference('X', SimpleNamespace(
                state=self.state, take='v1', action='check', prompt='Use @image1', input=[],
                aspect='3:4', resolution='2k', timeout=2))


if __name__ == '__main__':
    unittest.main()
