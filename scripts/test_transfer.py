"""Deterministic local HTTP fixtures. No GPU, credentials or external downloads."""
import asyncio
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import tempfile
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from aiohttp import web, ClientSession
import setup_models as m

class Transfers(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        header=b'{"x":{"dtype":"U8","shape":[200000],"data_offsets":[0,200000]}}'
        self.raw=struct.pack('<Q',len(header))+header+bytes(200000)
        self.log=[]
        self.actions=[]
        self.slow_fixture_active=False
        self.staged_prefix=None
        self.request_auth=[]
        self.parallel_payloads=None
        self.payloads_arrived=asyncio.Event()
        async def serve(req):
            start,end=map(int,req.headers['Range'][6:].split('-'))
            self.log.append((req.path,start,end))
            self.request_auth.append((req.path, req.headers.get("Authorization")))
            if start == end and self.probe_failures:
                status, retry = self.probe_failures.pop(0)
                return web.Response(status=status, headers={"Retry-After": retry})
            if req.path == "/gated":
                return web.Response(status=403)
            if self.parallel_payloads is not None and end > start:
                self.parallel_payloads -= 1
                if self.parallel_payloads == 0:
                    self.payloads_arrived.set()
                await self.payloads_arrived.wait()
            mode=self.actions.pop(0) if end and self.actions else 'ok'
            if req.path=='/bad' or mode=='reject':return web.Response(body=b'no')
            data=self.raw[start:end+1]
            headers={'Content-Range':f'bytes {start}-{end}/{len(self.raw)}'}
            if mode == "throttled":
                return web.Response(status=429, headers={"Retry-After": "0"})
            if mode=='changed':data=b'x'*len(data)
            if mode=='wrong':headers['Content-Range']='bytes 0-1/2'
            if self.slow_fixture_active and req.path=='/b' and end>start:
                (piece,) = self.stage.glob('*/piece-0')
                self.staged_prefix=piece.read_bytes()
            if mode=='below50':
                self.slow_fixture_active=True
                r=web.StreamResponse(status=206,headers=headers)
                await r.prepare(req)
                try:
                    for offset in range(0,len(data)//2,40_000):
                        await r.write(data[offset:offset+40_000])
                        await asyncio.sleep(.02)
                    await asyncio.sleep(1)
                except ConnectionError:
                    pass
                return r
            if mode=='slow25':
                r=web.StreamResponse(status=206,headers=headers);await r.prepare(req)
                try:
                    for i in range(30):
                        await r.write(data[i:i+1]);await asyncio.sleep(1)
                except ConnectionError:pass
                return r
            if mode=='silent':
                r=web.StreamResponse(status=206,headers=headers);await r.prepare(req);await asyncio.sleep(.35);return r
            if mode in ('stall','cut'):
                r=web.StreamResponse(status=206,headers=headers);await r.prepare(req)
                await r.write(data[:1300])
                if mode=='stall':await asyncio.sleep(.27)
                return r
            return web.Response(status=206,headers=headers,body=data)
        app=web.Application();app.router.add_get('/{name}',serve)
        self.server=web.AppRunner(app);await self.server.setup()
        site=web.TCPSite(self.server,'127.0.0.1',0);await site.start()
        self.url='http://127.0.0.1:'+str(site._server.sockets[0].getsockname()[1])
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.stage=self.root/'staging';self.stage.mkdir()
        self.dest=self.root/'small.safetensors'
        self.asset=dict(destination='odd/small.safetensors',urls=[self.url+'/a',self.url+'/b'],bytes=len(self.raw),sha256=hashlib.sha256(self.raw).hexdigest())
        self.client=ClientSession()
        self.probe_failures=[]
    async def asyncTearDown(self):
        await self.client.close();await self.server.cleanup();self.tmp.cleanup()
    async def run_transfer(self):
        await m.locked(self.client,self.asset,self.dest,self.stage)

    async def test_range_probe_recovers_after_two_retryable_responses(self):
        self.asset["urls"] = [self.url + "/a"]
        self.probe_failures = [(503, "0"), (429, "0")]
        await asyncio.wait_for(self.run_transfer(), 8)
        self.assertEqual([path for path, start, end in self.log if start == end], ["/a"] * 3)
        self.assertEqual(self.dest.read_bytes(), self.raw)

    async def test_verified_primary_defers_fallback_and_retains_bytes_on_recovery(self):
        self.asset["verified_mirror_primary"] = True
        self.actions = ["cut"]
        await self.run_transfer()
        self.assertEqual(self.log, [("/a", 0, 0), ("/a", 0, len(self.raw)-1), ("/b", 1300, len(self.raw)-1)])
        self.assertEqual(self.dest.read_bytes(), self.raw)

    async def test_range_probe_honors_retry_after_beyond_deadline(self):
        self.asset["urls"] = [self.url + "/a"]
        self.probe_failures = [(429, "600")]
        async with asyncio.timeout(2):
            with self.assertRaisesRegex(RuntimeError, "No compatible range source"):
                await self.run_transfer()
        self.assertEqual(self.log, [("/a", 0, 0)])
        self.assertFalse(self.dest.exists())
    async def test_main_installs_private_character_alongside_fixed_lora(self):
        base = "https://huggingface.co/fixture/private/resolve/"
        name = "extra-character.safetensors"
        revision = "a"*40
        private = base+revision+"/"+name
        fixed_name = "loras/lenovo_krea2.safetensors"
        fixed_url = "https://huggingface.co/fixture/fixed/resolve/"+revision+"/lenovo_krea2.safetensors"
        cdn = "https://fixture-cdn.example/a"
        digest = self.asset["sha256"]
        seen = []
        case = self

        class Hub:
            @contextlib.asynccontextmanager
            async def head(self,url,**kw):
                case.assertEqual(url,base+"main/"+name)
                case.assertEqual(kw["headers"]["Authorization"],"Bearer fixture-hf-token")
                case.assertFalse(kw["allow_redirects"])
                yield SimpleNamespace(status=302,headers={
                    "X-Repo-Commit":revision, "X-Linked-Etag":digest, "X-Linked-Size":str(len(case.raw))})

            @contextlib.asynccontextmanager
            async def get(self,url,**kw):
                seen.append(url)
                if url in (private,fixed_url):
                    case.assertEqual(kw["headers"]["Authorization"],"Bearer fixture-hf-token")
                    yield SimpleNamespace(status=302,headers={"Location":cdn})
                else:
                    case.assertEqual(url,cdn)
                    case.assertNotIn("Authorization",kw["headers"])
                    async with case.client.get(case.url+"/a",**kw) as response:
                        yield response

        @contextlib.asynccontextmanager
        async def session(**kw):
            try:
                yield Hub()
            finally:
                await kw["connector"].close()

        manifest = self.root/"assets.json"
        manifest.write_text(json.dumps([{**self.asset, "destination":fixed_name,"urls":[fixed_url]}]))
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ,{
                "COMFYUI_ROOT":str(self.root),"HF_TOKEN":"fixture-hf-token","CHARACTER_LORA_URL":base+"main/"+name
            },clear=True))
            stack.enter_context(patch.object(m,"MANIFEST",manifest))
            stack.enter_context(patch.object(m.aiohttp,"ClientSession",session))
            if os.name == "nt":
                stack.enter_context(patch.dict(sys.modules,{"fcntl":SimpleNamespace(flock=lambda *_:None, LOCK_EX=1)}))
            await m.main()
        character = "loras/character/"+name
        for destination in (fixed_name,character):
            self.assertEqual((self.root/"models"/destination).read_bytes(),self.raw)
        self.assertEqual(json.loads((self.root/".model-staging/character-selection.json").read_text()),character)
        self.assertIn(private,seen)
        self.assertIn(fixed_url,seen)

    async def test_deferred_probe_before_publication(self):
        self.asset['range_check']='requires_pod_auth'
        self.actions=['reject','reject']
        with self.assertRaises(RuntimeError):await self.run_transfer()
        self.assertFalse(self.dest.exists())
        self.assertTrue(all((s,e)==(1,1) for _,s,e in self.log))
        await self.run_transfer()
        self.assertEqual(self.dest.read_bytes(),self.raw)
    async def test_preferred_source_requires_token(self):
        self.asset["primary_token"] = "CIVITAI_TOKEN"
        with patch.dict(os.environ, {"CIVITAI_TOKEN": ""}):
            await self.run_transfer()
        self.assertEqual([path for path, _, _ in self.log], ["/b", "/b"])
        self.dest.unlink()
        self.log.clear()
        with patch.dict(os.environ, {"CIVITAI_TOKEN": "fixture"}):
            await self.run_transfer()
        self.assertEqual(self.log[:2], [("/a", 1, 1), ("/b", 1, 1)])
        self.assertEqual(self.log[2][0], "/a")
        self.assertEqual(self.dest.read_bytes(), self.raw)

    async def test_stall_and_alternate(self):
        self.actions=['stall']
        out=io.StringIO()
        with patch.object(m,'WINDOW',.12),patch.object(m,'INTERVAL',.035),contextlib.redirect_stdout(out):await self.run_transfer()
        self.assertIn('0.0 MB/s',out.getvalue())
        self.assertEqual([(u,s) for u,s,e in self.log if e],[('/a',0),('/b',1300)])
        self.assertEqual(self.dest.read_bytes(),self.raw)
    async def test_two_jobs_and_zero_byte_stall(self):
        self.actions=['silent']
        other={**self.asset,'destination':'other/healthy.safetensors'}
        separate=self.root/'second';separate.mkdir()
        out=io.StringIO()
        with patch.object(m,'WINDOW',.16),patch.object(m,'INTERVAL',.035),contextlib.redirect_stdout(out):
            await asyncio.gather(self.run_transfer(),m.locked(self.client,other,self.root/'healthy.safetensors',separate))
        self.assertEqual(self.dest.read_bytes(),self.raw)
        self.assertIn('0.0 MB/s',out.getvalue())
        self.assertTrue((self.root/'healthy.safetensors').is_file())
    async def test_restart(self):
        self.actions=['cut']
        with patch.object(m,'RETRIES',1),self.assertRaises(ExceptionGroup):await self.run_transfer()
        self.assertFalse(self.dest.exists())
        await self.run_transfer()
        self.assertEqual([s for u,s,e in self.log if e],[0,1300])
    async def test_bad_source(self):
        self.asset['urls']=[self.url+'/bad']
        with self.assertRaises(RuntimeError):await self.run_transfer()
        self.assertFalse(self.dest.exists())
    async def test_refused_nonzero_range_keeps_prefix(self):
        self.asset['urls'].append(self.url+'/c')
        self.actions=['cut','reject','ok']
        await self.run_transfer()
        self.assertEqual([(p,s) for p,s,e in self.log if e],
                         [('/a',0),('/b',1300),('/c',1300)])
        self.assertEqual(self.dest.read_bytes(),self.raw)
    async def test_changed_object(self):
        self.dest.write_bytes(b'old')
        self.actions=['changed']
        with self.assertRaises(ValueError):await self.run_transfer()
        self.assertEqual(self.dest.read_bytes(),b'old')
    async def test_multipart(self):
        self.actions=['cut','ok','ok']
        with patch.object(m,'range_count',return_value=3):await self.run_transfer()
        starts=[s for u,s,e in self.log if e]
        self.assertCountEqual(starts,[0,len(self.raw)//3,len(self.raw)*2//3,1300])
        self.assertEqual(self.dest.read_bytes(),self.raw)
    async def test_invalid_range(self):
        self.actions=['wrong','ok']
        await self.run_transfer()
        self.assertEqual([s for u,s,e in self.log if e],[0,0])
    async def test_exact_reconnect_below_50_while_bytes_arrive(self):
        count = 1_200_000
        header = f'{{"x":{{"dtype":"U8","shape":[{count}],"data_offsets":[0,{count}]}}}}'.encode()
        self.raw = struct.pack('<Q',len(header)) + header + bytes(count)
        self.asset.update(bytes=len(self.raw), sha256=hashlib.sha256(self.raw).hexdigest())
        self.actions = ['below50']
        out = io.StringIO()
        with patch.object(m,'WINDOW',.25),patch.object(m,'RATE',50_000_000),contextlib.redirect_stdout(out):
            await self.run_transfer()
        requests = [(path,start,end) for path,start,end in self.log if end > start]
        self.assertEqual([entry[0] for entry in requests], ['/a','/b'])
        self.assertEqual(requests[0][1], 0)
        resumed_at=requests[1][1]
        self.assertGreater(resumed_at,0)
        self.assertLess(resumed_at,len(self.raw))
        self.assertEqual(self.staged_prefix,self.raw[:resumed_at])
        self.assertIn(f"reconnect at {requests[1][1]}", out.getvalue())
        self.assertIn("below 50.0 MB/s minimum", out.getvalue())
        self.assertEqual(self.dest.read_bytes(),self.raw)

    async def test_multipart_finishing_hashes_as_it_assembles(self):
        out = io.StringIO()
        with patch.object(m,'range_count',return_value=3),contextlib.redirect_stdout(out):
            await self.run_transfer()
        self.assertIn('received; assembling and hashing',out.getvalue())
        self.assertIn('Installed and verified',out.getvalue())
        self.assertNotIn('0.0 MB/s',out.getvalue())
        self.assertEqual(self.dest.read_bytes(),self.raw)

    async def test_gated_denial_uses_anonymous_four_range_fallback(self):
        official, mirror = self.url + "/gated", self.url + "/b"
        self.asset.update(urls=[official, mirror], gated="auto", primary_token="HF_TOKEN",
                          anonymous_urls=[mirror])
        self.parallel_payloads = 4
        with patch.dict(os.environ, {"HF_TOKEN": "fixture-token"}), \
             patch.object(m, "headers_for", return_value={"Authorization": "Bearer fixture-token"}), \
             patch.object(m, "DIRECT_STAGE_MIN", 1), patch.object(m, "range_count", return_value=4):
            await asyncio.wait_for(self.run_transfer(), timeout=5)
        self.assertIn(("/gated", "Bearer fixture-token"), self.request_auth)
        self.assertEqual([auth for path, auth in self.request_auth if path == "/b"], [None] * 5)
        size = len(self.raw)
        self.assertCountEqual([(start, end) for path, start, end in self.log if path == "/b" and end > start],
                              [(size*i//4, size*(i+1)//4-1) for i in range(4)])
        self.assertEqual(self.dest.read_bytes(), self.raw)

    async def test_gated_official_stays_first_when_authorized(self):
        official, mirror = self.url + "/a", self.url + "/b"
        self.asset.update(urls=[official, mirror], gated="auto", primary_token="HF_TOKEN",
                          anonymous_urls=[mirror])
        with patch.dict(os.environ, {"HF_TOKEN": "fixture-token"}):
            await self.run_transfer()
        self.assertEqual([path for path, start, end in self.log if end > start], ["/a"])
        self.assertEqual(self.dest.read_bytes(), self.raw)

    async def test_gated_and_fallback_unavailable_keep_file_unpublished(self):
        self.asset.update(urls=[self.url + "/gated", self.url + "/bad"], gated="auto",
                          primary_token="HF_TOKEN", anonymous_urls=[self.url + "/bad"])
        with patch.dict(os.environ, {"HF_TOKEN": "fixture-token"}):
            with self.assertRaisesRegex(m.InstallIssue, "HF_TOKEN read access"):
                await self.run_transfer()
        self.assertFalse(self.dest.exists())

    async def test_direct_stage_resumes_without_fetching_completed_ranges(self):
        payload = bytes((i//997) % 251 for i in range(200000))
        self.raw = self.raw[:-200000] + payload
        self.asset["sha256"] = hashlib.sha256(self.raw).hexdigest()
        self.actions = ["cut", "ok", "ok"]
        with patch.object(m, "DIRECT_STAGE_MIN", 1), patch.object(m, "range_count", return_value=3):
            with patch.object(m, "RETRIES", 1), self.assertRaises(ExceptionGroup):
                await self.run_transfer()
            stage, = self.stage.glob("*/direct-stage")
            self.assertEqual((stage/"range-0.cursor").read_text(), "1300")
            self.assertFalse(self.dest.exists())
            self.log.clear()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                await self.run_transfer()
            self.assertEqual([start for _,start,end in self.log if end], [1300])
            self.assertIn("hashing staged file", out.getvalue())
            self.assertIn("first payload on 1/3 ranges", out.getvalue())
            self.assertIn("max admitted-to-first-byte", out.getvalue())
            self.assertNotIn("assembling and hashing", out.getvalue())
        self.assertEqual(self.dest.read_bytes(), self.raw)
        self.assertFalse(list(self.stage.rglob("assembled")))
        self.assertFalse(list(stage.glob("*.cursor")))

    async def test_direct_stage_retries_at_exact_offset_on_same_run(self):
        self.actions = ["cut", "ok", "ok"]
        with patch.object(m, "DIRECT_STAGE_MIN", 1), patch.object(m, "range_count", return_value=3):
            await self.run_transfer()
        requests = [(url,start) for url,start,end in self.log if end]
        self.assertCountEqual(requests, [("/a",0),("/a",len(self.raw)//3),
                                        ("/a",2*len(self.raw)//3),("/b",1300)])
        self.assertEqual(self.dest.read_bytes(), self.raw)

    async def test_direct_stage_rejects_bad_hash_and_preserves_destination(self):
        self.dest.write_bytes(b"old")
        self.actions = ["changed", "ok", "ok"]
        with patch.object(m, "DIRECT_STAGE_MIN", 1), patch.object(m, "range_count", return_value=3):
            with self.assertRaisesRegex(ValueError, "Integrity failed"):
                await self.run_transfer()
        self.assertEqual(self.dest.read_bytes(), b"old")

    async def test_doubled_ranges_start_together_and_cover_exact_bytes(self):
        size = len(self.raw)
        with patch.object(m, "DIRECT_STAGE_MIN", 1):
            for baseline in (2, 3, 4):
                with self.subTest(baseline=baseline), patch.object(m, "pieces", return_value=baseline):
                    self.dest.unlink(missing_ok=True)
                    self.log.clear()
                    self.payloads_arrived.clear()
                    count = baseline * 2
                    self.parallel_payloads = count
                    await asyncio.wait_for(self.run_transfer(), timeout=5)
                    self.assertCountEqual([(start, end) for _, start, end in self.log if end > start],
                                          [(size*i//count, size*(i+1)//count-1) for i in range(count)])
                    self.assertEqual(self.dest.read_bytes(), self.raw)

    async def test_qwen_and_projector_overrides_cover_exact_bytes_with_parallel_requests(self):
        size = len(self.raw)
        for count, direct_threshold in ((12, 1), (5, size + 1)):
            with self.subTest(count=count), patch.object(m, "DIRECT_STAGE_MIN", direct_threshold):
                self.dest.unlink(missing_ok=True)
                self.log.clear()
                self.payloads_arrived.clear()
                self.parallel_payloads = count
                self.asset["parallel_ranges"] = count
                await asyncio.wait_for(self.run_transfer(), timeout=5)
                self.assertCountEqual([(start, end) for _, start, end in self.log if end > start],
                                      [(size*i//count, size*(i+1)//count-1) for i in range(count)])
                self.assertEqual(self.dest.read_bytes(), self.raw)

    async def test_qwen_twelve_part_stage_resumes_at_exact_byte_after_lower_cap(self):
        self.asset["parallel_ranges"] = 12
        self.actions = ["cut", *["ok"] * 11]
        with patch.object(m, "DIRECT_STAGE_MIN", 1):
            with patch.object(m, "RETRIES", 1), self.assertRaises(ExceptionGroup):
                await self.run_transfer()
            self.log.clear()
            with patch.dict(os.environ, {"MODEL_STREAMS_PER_LARGE_FILE": "8"}):
                await self.run_transfer()
        self.assertEqual([start for _, start, end in self.log if end], [1300])
        self.assertEqual(self.dest.read_bytes(), self.raw)

    async def test_legacy_direct_layout_resumes_after_count_and_mode_change(self):
        with patch.object(m, "DIRECT_STAGE_MIN", 1), patch.object(m, "pieces", return_value=4):
            self.actions = ["cut", "ok", "ok", "ok"]
            with patch.dict(os.environ, {"MODEL_STREAMS_PER_LARGE_FILE": "4"}), \
                 patch.object(m, "RETRIES", 1), self.assertRaises(ExceptionGroup):
                await self.run_transfer()
            self.assertFalse(self.dest.exists())
            self.log.clear()
            with patch.dict(os.environ, {"MODEL_MULTIPART_STAGE": "pieces", "MODEL_STREAMS_PER_LARGE_FILE": ""}):
                await self.run_transfer()
            self.assertEqual([start for _, start, end in self.log if end], [1300])
            self.assertEqual(self.dest.read_bytes(), self.raw)
            self.assertFalse(list(self.stage.glob("*-8")))

    async def test_throttled_eight_range_retry_keeps_committed_prefix(self):
        self.actions = ["cut", *["ok"]*7, "throttled"]
        with patch.object(m, "DIRECT_STAGE_MIN", 1), patch.object(m, "pieces", return_value=4):
            await self.run_transfer()
        retries = [(path, start) for path, start, end in self.log if end and start == 1300]
        self.assertEqual(retries, [("/b", 1300), ("/a", 1300)])
        self.assertEqual(self.dest.read_bytes(), self.raw)

    async def test_retry_after_releases_the_range_slot_during_cooldown(self):
        self.actions = ["throttled"]
        scheduler = m.RangeScheduler(1, set())
        cooldowns = {}
        offsets = [0, 0]
        target = self.root / "range"
        start = len(self.raw)//2
        with patch.object(m, "retry_delay", return_value=0.4):
            active = asyncio.create_task(m.move_piece(
                self.client, self.asset, target, start, len(self.raw)-1, 1,
                [self.url+"/a"], offsets, extra_slots=scheduler, cooldowns=cooldowns))
            try:
                async with asyncio.timeout(2):
                    while not cooldowns:
                        await asyncio.sleep(0.001)
                async with asyncio.timeout(0.2):
                    async with scheduler.slot("unrelated"):
                        self.assertFalse(active.done())
                        self.assertEqual(len(self.log), 1)
                await asyncio.wait_for(active, timeout=2)
            finally:
                if not active.done():
                    active.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await active
        self.assertEqual([start_at for _,start_at,_ in self.log], [start, start])
        self.assertEqual(target.read_bytes(), self.raw[start:])

    async def test_first_range_has_access_while_extra_budget_is_busy(self):
        held = asyncio.Semaphore(0)
        size = len(self.raw)
        offsets = [0, 0]
        first = self.root / "first"
        second = self.root / "second"
        waiting = asyncio.create_task(m.move_piece(
            self.client, self.asset, second, size//2, size-1, 1, self.asset["urls"], offsets, extra_slots=held))
        try:
            await asyncio.wait_for(m.move_piece(
                self.client, self.asset, first, 0, size//2-1, 0, self.asset["urls"], offsets, extra_slots=held), timeout=2)
            self.assertFalse(waiting.done())
        finally:
            held.release()
            await asyncio.wait_for(waiting, timeout=2)
        self.assertEqual(first.read_bytes() + second.read_bytes(), self.raw)

    def test_default_video_and_character_size_tiers_and_explicit_cap(self):
        self.assertEqual([m.range_count(size, "diffusion_models/test", "") for size in
                          (400_000_000, 400_000_001, 1_000_000_001, 8_000_000_001)], [1, 4, 6, 8])
        self.assertEqual(m.range_count(253_815_318, "vae/wan", None), 6)
        self.assertEqual(m.range_count(457_000_000, "loras/mila", None), 4)
        self.assertEqual(m.range_count(13_491_923_224, "diffusion_models/raw", "3"), 3)
        self.assertEqual(m.range_count(13_491_923_224, "diffusion_models/raw", "8"), 8)
        self.assertEqual(m.range_count(13_491_923_224, "diffusion_models/raw", "12"), 8)
        with self.assertRaisesRegex(m.InstallIssue, "1 through 12"):
            m.range_count(13_491_923_224, "diffusion_models/raw", "13")

    async def test_smaller_vae_cap_keeps_partially_downloaded_old_layout(self):
        self.asset["max_parallel_ranges"] = 2
        stage = self.stage / f"{self.asset['sha256']}-{len(self.raw)}-6"
        stage.mkdir()
        (stage / "piece-0").write_bytes(self.raw[:1300])
        with patch.object(m, "range_count", return_value=6):
            await self.run_transfer()
        payloads = [start for _, start, end in self.log if end > start]
        self.assertCountEqual(payloads, [1300] + [len(self.raw)*i//6 for i in range(1,6)])
        self.assertEqual(self.dest.read_bytes(), self.raw)
        self.assertFalse(list(self.stage.glob("*-2")))

    async def test_direct_stage_honors_existing_legacy_pieces(self):
        stage = self.stage/(self.asset["sha256"]+"-"+str(len(self.raw))+"-3")
        stage.mkdir()
        (stage/"piece-0").write_bytes(self.raw[:1300])
        with patch.object(m, "DIRECT_STAGE_MIN", 1), patch.object(m, "range_count", return_value=3):
            await self.run_transfer()
        self.assertCountEqual([start for _,start,end in self.log if end],
                              [1300,len(self.raw)//3,2*len(self.raw)//3])
        self.assertEqual(self.dest.read_bytes(), self.raw)
        self.assertFalse((stage/"direct-stage").exists())

    async def test_production_window(self):
        self.actions=['slow25']
        out=io.StringIO()
        with contextlib.redirect_stdout(out):await self.run_transfer()
        spans=[s for u,s,e in self.log if e]
        self.assertEqual(len(spans),2)
        self.assertTrue(20<=spans[1]<=27,spans)
        self.assertGreaterEqual(out.getvalue().count('0.0 MB/s'),4)
        self.assertEqual(self.dest.read_bytes(),self.raw)
    def test_boundaries(self):
        self.assertEqual([m.pieces(n) for n in [1,400000000,400000001,1000000000,1000000001,8000000000,8000000001]],[1,1,2,2,3,3,4])
    async def test_character(self):
        from unittest.mock import MagicMock,AsyncMock
        fake=MagicMock()
        fake.get.return_value.__aenter__.return_value.status=200
        fake.get.return_value.__aenter__.return_value.json=AsyncMock(return_value={'sha':'d'*40,'siblings':[{'rfilename':'name.safetensors','size':457000000,'lfs':{'sha256':'f'*64}}]})
        with patch.dict('os.environ',{'HF_TOKEN':'fixture','CHARACTER_LORA_URL':'https://huggingface.co/test/private/resolve/main/name.safetensors'},clear=True):
            a=await m.character(fake)
            self.assertEqual(a['destination'],'loras/character/name.safetensors')
            self.assertIn('d'*40,a['urls'][0]);self.assertEqual(m.pieces(a['bytes']),2)
            self.assertFalse(m.headers_for('https://cdn.example.test'))
            self.assertEqual(fake.get.call_args.kwargs['headers']['Authorization'],'Bearer fixture')
class Scheduling(unittest.IsolatedAsyncioTestCase):
    async def test_priority_jumps_busy_queue_and_regular_files_take_turns(self):
        scheduler = m.RangeScheduler(1, {"raw"}, grace=0, secondary={"beyond"})
        order = []

        async def take(model, label):
            async with scheduler.slot(model):
                order.append(label)

        async with scheduler.slot("existing"):
            tasks = [asyncio.create_task(take(model, label)) for model, label in
                     (("a", "a1"), ("a", "a2"), ("depth", "depth"), ("raw", "raw"), ("beyond", "beyond"))]
            await asyncio.sleep(0)
            self.assertEqual(order, [])
        await asyncio.wait_for(asyncio.gather(*tasks), timeout=2)
        self.assertEqual(order, ["raw", "beyond", "a1", "depth", "a2"])

    async def test_legacy_fifo_leaves_late_critical_range_behind_burst(self):
        orders = []
        for scheduler in (asyncio.Semaphore(1), m.RangeScheduler(1, {"raw"}, grace=0)):
            order = []

            async def record(model, label):
                slot = scheduler.slot(model) if isinstance(scheduler, m.RangeScheduler) else scheduler
                async with slot:
                    order.append(label)

            slot = scheduler.slot("occupied") if isinstance(scheduler, m.RangeScheduler) else scheduler
            async with slot:
                tasks = [asyncio.create_task(record(model, label)) for model, label in
                         (("early", 1), ("early", 2), ("early", 3), ("raw", 4))]
                await asyncio.sleep(0)
            await asyncio.wait_for(asyncio.gather(*tasks), timeout=2)
            orders.append(order)
        self.assertEqual(orders, [[1, 2, 3, 4], [4, 1, 2, 3]])

    async def test_unused_grace_reserve_is_released_and_cancellation_clears_queue(self):
        scheduler = m.RangeScheduler(2, {"raw"}, grace=0.04)

        async def take(model):
            async with scheduler.slot(model):
                return model

        async with scheduler.slot("a"):
            blocked = asyncio.create_task(take("b"))
            cancelled = asyncio.create_task(take("cancelled"))
            await asyncio.sleep(0)
            self.assertFalse(blocked.done())
            cancelled.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await cancelled
            self.assertEqual(await asyncio.wait_for(blocked, timeout=1), "b")
        self.assertEqual(scheduler.active.total(), 0)
        self.assertFalse(scheduler.pending)

    def test_retry_after_seconds_and_http_date(self):
        self.assertEqual(m.retry_delay("60"), 60)
        with patch.object(m.time, "time", return_value=0):
            self.assertEqual(m.retry_delay("Thu, 01 Jan 1970 00:01:00 GMT"), 60)

    async def test_connector_trace_reports_actual_wait(self):
        entered = asyncio.Event()
        release = asyncio.Event()
        queued = asyncio.Event()
        trace = m.connection_trace()

        async def observed_queue(_session, _context, _params):
            queued.set()

        trace.on_connection_queued_start.append(observed_queue)

        async def handle(_request):
            entered.set()
            await release.wait()
            return web.Response(body=b"x")

        app = web.Application()
        app.router.add_get("/", handle)
        runner = web.AppRunner(app)
        await runner.setup()
        try:
            site = web.TCPSite(runner,"127.0.0.1",0)
            await site.start()
            url = "http://127.0.0.1:" + str(site._server.sockets[0].getsockname()[1])
            # The HTTP server and connector exercise real contention. Use a controlled
            # clock for the trace callbacks so Windows timer resolution cannot affect it.
            with patch.object(m, "time", wraps=m.time) as clock:
                clock.monotonic.side_effect = [10.0, 10.25]
                async with ClientSession(connector=m.aiohttp.TCPConnector(limit=1),
                                         trace_configs=[trace]) as client:
                    first = asyncio.create_task(client.get(url))
                    await asyncio.wait_for(entered.wait(), timeout=2)
                    timing = {"connector_wait": 0.0}
                    second = asyncio.create_task(client.get(url, trace_request_ctx=timing))
                    try:
                        await asyncio.wait_for(queued.wait(), timeout=2)
                        self.assertEqual(timing["connector_start"], 10.0)
                        self.assertFalse(second.done())
                    finally:
                        release.set()
                        for response in await asyncio.wait_for(asyncio.gather(first, second), timeout=2):
                            response.release()
                    self.assertEqual(timing["connector_wait"], 0.25)
        finally:
            release.set()
            await runner.cleanup()


class StartupRecovery(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_character(self):
        from unittest.mock import MagicMock
        client=MagicMock()
        with patch.dict('os.environ',{},clear=True):
            self.assertIsNone(await m.character(client))
        client.head.assert_not_called()
        client.get.assert_not_called()

    async def test_private_character_direct_identity(self):
        from unittest.mock import MagicMock
        client=MagicMock()
        head=client.head.return_value.__aenter__.return_value
        head.status=302
        head.headers={'X-Repo-Commit':'1'*40,'X-Linked-Etag':'"'+('e'*64)+'"','X-Linked-Size':'457000000'}
        with patch.dict('os.environ',{'HF_TOKEN':' fixture ','CHARACTER_LORA_URL':'https://huggingface.co/a/b/blob/main/private.safetensors'},clear=True):
            asset=await m.character(client)
        self.assertEqual(asset['bytes'],457000000)
        self.assertEqual(asset['urls'],['https://huggingface.co/a/b/resolve/'+('1'*40)+'/private.safetensors'])
        self.assertEqual(client.head.call_args.kwargs['headers'],{'Authorization':'Bearer fixture'})
        self.assertFalse(client.head.call_args.kwargs['allow_redirects'])
        client.get.assert_not_called()

    async def test_exact_workflow_character_destination(self):
        from unittest.mock import MagicMock
        name = "mila-volkov.safetensors"
        client = MagicMock()
        head = client.head.return_value.__aenter__.return_value
        head.status = 302
        head.headers = {"X-Repo-Commit":"1"*40,"X-Linked-Etag":'"'+("e"*64)+'"',"X-Linked-Size":"457000000"}
        with patch.dict("os.environ",{"CHARACTER_LORA_URL":f"https://huggingface.co/a/b/resolve/main/{name}"},clear=True):
            asset = await m.character(client)
        self.assertEqual(asset["destination"],f"loras/{name}")
        self.assertEqual(m.pieces(asset["bytes"]),2)

    async def test_denied_character_diagnostic(self):
        from unittest.mock import MagicMock
        client=MagicMock()
        client.head.return_value.__aenter__.return_value.status=401
        client.get.return_value.__aenter__.return_value.status=401
        with patch.dict('os.environ',{'CHARACTER_LORA_URL':'https://huggingface.co/a/b/resolve/main/private.safetensors?secret=fixture'},clear=True):
            with self.assertRaisesRegex(m.InstallIssue,'identity lookup HTTP 401') as raised:
                await m.character(client)
        self.assertNotIn('fixture',str(raised.exception))

    def test_nonpublic_download_hosts(self):
        for url in ("https://127.0.0.1/a","https://169.254.169.254/a","https://[::1]/a","http://example.com/a"):
            with self.subTest(url=url),self.assertRaises(m.InstallIssue):
                m.check_url(url)


if __name__=="__main__":
    unittest.main(verbosity=2)
