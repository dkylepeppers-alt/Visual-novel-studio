"""No network or account required."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image
import render_scene as r


class SceneTest(unittest.TestCase):
    def test_quote_submit_retry_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            buf = io.BytesIO()
            Image.new('RGB', (160,90)).save(buf,'PNG')
            raw = buf.getvalue()
            sha = r.sha256(raw).hexdigest()
            (root/sha).write_bytes(raw)
            frame = dict(id='F01', status='held', prompt_status='partial',
                         inputs=[dict(slot=1,asset='C01',role='Face')],
                         prompt='@image1 controls identity. Jo squints at the light.')
            a = SimpleNamespace(state=root, files=root, manifest=root/'frames',
                                assets=root/'assets', frame='F01', take='v01',
                                action='quote', timeout=2, ceiling=None)
            a.assets.write_text('id,sha256\nC01,'+sha+'\n')
            r.save(a.manifest,[frame])
            calls, submitted = [], []
            expiry = '2099-01-01T00:00:00Z'

            def fake(url, method='GET', payload=None, headers=None, timeout=120):
                if url.startswith('https://storage.invalid/'):
                    self.assertNotIn('Authorization', headers or {})
                    if method=='PUT':
                        self.assertEqual(payload, raw)
                        return b''
                    return raw
                self.assertEqual(headers['Authorization'], 'Bearer offline-test')
                name = url.split('?')[0].split('/')[-1]
                calls.append(name)
                if name=='models':
                    result = dict(items=[dict(model=r.MODEL,enabled=True,available=True,
                                              inputSchema={'type':'object'})])
                elif name=='upload-url':
                    result = dict(uploadUrl='https://storage.invalid/ref',fileId='fil_1')
                elif name=='commit':
                    result = dict(uri='spicy://f/fil_1',expiresAt=expiry)
                elif name=='quote':
                    result = dict(quoteId='q1',estimatedCost='0.119',expiresAt=expiry)
                elif name=='createTask':
                    submitted.append((headers['Idempotency-Key'],payload))
                    if len(submitted)==1:
                        raise TimeoutError()
                    result = dict(taskId='job_test')
                elif name=='recordInfo':
                    result = dict(state='succeeded', settled=True, cost='0.119',
                                  output=dict(assets=[dict(url='https://storage.invalid/png')]))
                else:
                    raise AssertionError(name)
                return json.dumps(dict(data=result)).encode()

            with patch.dict(r.os.environ,SPICYAPI_API_KEY='offline-test'), patch.object(r,'transfer',fake):
                r.run(a)
                self.assertNotIn('createTask',calls)
                a.action, a.ceiling = 'submit','0.10'
                with self.assertRaises(ValueError): r.run(a)
                a.ceiling='0.119'
                r.save(a.manifest,[dict(frame,prompt=frame['prompt']+' changed')])
                with self.assertRaises(ValueError): r.run(a)
                r.save(a.manifest,[frame])
                with self.assertRaises(TimeoutError): r.run(a)
                with self.assertRaises(ValueError): r.run(a)
                a.action='retry'
                r.run(a)
                self.assertEqual(submitted[0],submitted[1])
                self.assertEqual(json.loads(submitted[1][1])['expectedCost'],'0.119')
                a.action='resume'
                r.run(a)
                self.assertEqual(len(submitted),2)
                self.assertEqual(calls.count('upload-url'),1)
                self.assertEqual((root/'take-F01-v01-01.png').read_bytes(),raw)
                self.assertEqual(r.read(root/'take-F01-v01.json')['review'],'pending')

    def test_direct_submit_without_quote(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            buf = io.BytesIO()
            Image.new('RGB', (160,90)).save(buf,'PNG')
            raw = buf.getvalue()
            sha = r.sha256(raw).hexdigest()
            (root/sha).write_bytes(raw)
            # Browser-made frames carry no status field.
            frame = dict(id='F01', inputs=[dict(slot=1,asset='C01',role='Identity')],
                         prompt='@image1 controls identity. Jo smiles, eyes on the door.')
            a = SimpleNamespace(state=root, files=root, manifest=root/'frames',
                                assets=root/'assets', frame='F01', take='v01',
                                action='check', timeout=2, ceiling=None)
            a.assets.write_text('id,sha256\nC01,'+sha+'\n')
            r.save(a.manifest,[frame])
            calls, submitted = [], []

            def fake(url, method='GET', payload=None, headers=None, timeout=120):
                if url.startswith('https://storage.invalid/'):
                    return raw if method == 'GET' else b''
                name = url.split('?')[0].split('/')[-1]
                calls.append(name)
                result = {
                    'models': dict(items=[dict(model=r.MODEL,enabled=True,available=True,inputSchema={'type':'object'})]),
                    'upload-url': dict(uploadUrl='https://storage.invalid/ref',fileId='fil_1'),
                    'commit': dict(uri='spicy://f/fil_1',expiresAt='2099-01-01T00:00:00Z'),
                    'createTask': dict(taskId='job_direct'),
                    'recordInfo': dict(state='succeeded',output=dict(assets=[dict(url='https://storage.invalid/png')])),
                }[name]
                if name == 'createTask':
                    submitted.append(json.loads(payload))
                return json.dumps(dict(data=result)).encode()

            with patch.dict(r.os.environ,SPICYAPI_API_KEY='offline-test'), patch.object(r,'transfer',fake):
                r.run(a)
                self.assertEqual(calls, [])
                a.action = 'submit'
                r.run(a)
                self.assertNotIn('quote', calls)
                self.assertNotIn('quoteId', submitted[0])
                self.assertEqual(submitted[0]['input']['image_urls'], ['spicy://f/fil_1'])
                with self.assertRaises(ValueError): r.run(a)
                self.assertEqual(len(submitted), 1)
                self.assertEqual((root/'take-F01-v01-01.png').read_bytes(), raw)

    def test_oversized_reference_is_reencoded(self):
        import os as _os
        noise = Image.frombytes('RGB', (400, 300), _os.urandom(400*300*3))
        buf = io.BytesIO()
        noise.save(buf, 'PNG')
        raw = buf.getvalue()
        same, mime, note = r.fit(raw, 'image/png', limit=len(raw))
        self.assertEqual((same, mime, note), (raw, 'image/png', None))
        small, mime, note = r.fit(raw, 'image/png', limit=len(raw)//3)
        self.assertLessEqual(len(small), len(raw)//3)
        self.assertEqual(mime, 'image/jpeg')
        self.assertTrue(note.startswith('jpeg'))
        with Image.open(io.BytesIO(small)) as im:
            self.assertEqual(im.format, 'JPEG')
