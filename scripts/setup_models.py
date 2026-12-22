"""Concurrent, byte-resumable installation. All transfer state stays outside models/."""
import asyncio
import contextlib
from collections import Counter, deque
from email.utils import parsedate_to_datetime
import hashlib
import ipaddress
from aiohttp.resolver import ThreadedResolver
import json
import os
from pathlib import Path
import random
import re
import time
from urllib.parse import quote, unquote, urljoin, urlsplit

import aiohttp

import direct_stage

MANIFEST = Path("/usr/local/share/runpod/assets.lock.json")

WINDOW = 25
RATE = 2_000_000
INTERVAL = 5
RETRIES = 9
CHUNK = 256 * 1024
DIRECT_STAGE_MIN = 4_000_000_000
MODEL_CONNECTION_CEILING = 96
MAX_FILE_RANGES = 12
PROBE_RETRY_WINDOW = 90
PRIORITY_ASSETS = frozenset({"diffusion", "encoder", "vae", "phone"})
MILA_URL = "https://huggingface.co/angoorr/character-loras/resolve/main/mila-volkov.safetensors"


def character_url(env):
    return env.get("CHARACTER_LORA_URL", "").strip() or (MILA_URL if env.get("HF_TOKEN", "").strip() and env.get("DOWNLOAD_BUNDLED_MILA", "1") == "1" else "")


class PublicResolver(ThreadedResolver):
    async def resolve(self, host, port=0, family=0):
        addresses = await super().resolve(host, port, family)
        if not addresses or any(not ipaddress.ip_address(a["host"]).is_global for a in addresses):
            raise OSError("Non-public download destination")
        return addresses


def check_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise InstallIssue("Expected an HTTPS download URL without user information")
    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        if "." not in parsed.hostname:
            raise InstallIssue("Expected a public download host") from None
    else:
        if not address.is_global:
            raise InstallIssue("Non-public download destination")


def pieces(n):
    return 1 + (n > 400_000_000) + (n > 1_000_000_000) + (n > 8_000_000_000)


def limit_ranges(count, size, cap):
    if cap:
        if cap not in {str(value) for value in range(1, MAX_FILE_RANGES + 1)}:
            raise InstallIssue(f"MODEL_STREAMS_PER_LARGE_FILE must be 1 through {MAX_FILE_RANGES}")
        count = min(count, max(2 if size > 400_000_000 else 1, int(cap)))
    return count


def range_count(size, destination, cap):
    count = pieces(size)
    if destination.startswith("vae/") and 64 * 1024**2 <= size <= 400_000_000:
        count = 3
    if count > 1:
        count *= 2
    return limit_ranges(count, size, cap)


def planned_range_count(asset, size, configured_cap):
    if "parallel_ranges" in asset:
        count = asset["parallel_ranges"]
        if type(count) is not int or not 1 <= count <= MAX_FILE_RANGES:
            raise InstallIssue(f"Invalid parallel_ranges for {asset['destination']}")
        return limit_ranges(count, size, configured_cap)
    count = range_count(size, asset["destination"], configured_cap)
    return min(count, asset.get("max_parallel_ranges", count))


def staging_layout(lockdir, digest, size, requested):
    prefix = f"{digest}-{size}-"
    for count in dict.fromkeys((requested, *range(MAX_FILE_RANGES, 0, -1))):
        stage = lockdir / f"{prefix}{count}"
        direct = any((stage / "direct-stage").glob("range-*.cursor"))
        pieces_exist = any(piece.is_file() and piece.stat().st_size
                           for piece in (stage / f"piece-{i}" for i in range(count)))
        if direct or pieces_exist:
            if direct and pieces_exist:
                raise InstallIssue("Conflicting resume data in direct and separate range files")
            return stage, count, direct
    return lockdir / f"{prefix}{requested}", requested, False


def log(msg):
    print(msg, flush=True)


class RangeScheduler:
    """Allocate extra HTTP requests by file without interrupting active ranges."""

    def __init__(self, capacity, priority, grace=3.0, secondary=()):
        self.capacity = capacity
        self.priority = frozenset(priority)
        self.secondary = frozenset(secondary)
        self.unseen = set(priority)
        self.grace_end = time.monotonic() + grace
        self.active = Counter()
        self.pending = {}
        self.changed = asyncio.Condition()

    def _next(self, grace_remaining):
        active = self.active.total()
        if active >= self.capacity:
            return None
        for model in self.pending:
            if model in self.priority and self.active[model] < 3:
                return model
        for model in self.pending:
            if model in self.secondary:
                return model
        reserved = min(self.capacity - 1, 3 * len(self.unseen)) if grace_remaining > 0 else 0
        if active < self.capacity - reserved:
            return next(iter(self.pending), None)
        return None

    @contextlib.asynccontextmanager
    async def slot(self, model):
        ticket = object()
        async with self.changed:
            self.unseen.discard(model)
            queue = self.pending.setdefault(model, deque())
            queue.append(ticket)
            self.changed.notify_all()
            try:
                while True:
                    grace = self.grace_end - time.monotonic()
                    if queue[0] is ticket and self._next(grace) == model:
                        break
                    if grace > 0:
                        with contextlib.suppress(TimeoutError):
                            async with asyncio.timeout(grace):
                                await self.changed.wait()
                    else:
                        await self.changed.wait()
            finally:
                queue.remove(ticket)
                self.pending.pop(model)
                if queue:
                    self.pending[model] = queue
                self.changed.notify_all()
            self.active[model] += 1
        try:
            yield
        finally:
            async with self.changed:
                self.active[model] -= 1
                self.changed.notify_all()


class SourceBusy(OSError):
    def __init__(self, status, until):
        super().__init__(f"HTTP {status}: source cooling down" if status else "shared source cooldown")
        self.until = until


def retry_delay(value):
    if value and value.isascii() and value.isdecimal() and len(value) <= 10:
        return float(value)
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError, OverflowError, OSError, AttributeError):
        return 2.0


def connection_trace():
    trace = aiohttp.TraceConfig()

    async def queued(_session, context, _params):
        if context.trace_request_ctx is not None:
            context.trace_request_ctx["connector_start"] = time.monotonic()

    async def admitted(_session, context, _params):
        timing = context.trace_request_ctx
        if timing is not None and "connector_start" in timing:
            timing["connector_wait"] += time.monotonic() - timing.pop("connector_start")

    trace.on_connection_queued_start.append(queued)
    trace.on_connection_queued_end.append(admitted)
    return trace


class CivitaiUnauthorized(OSError):
    """The Civitai download origin rejected this credential."""

def headers_for(url):
    host = urlsplit(url).netloc
    key = {'huggingface.co':'HF_TOKEN','civitai.com':'CIVITAI_TOKEN','civitai.red':'CIVITAI_TOKEN'}.get(host)
    token = os.environ.get(key, '').strip() if key else ''
    return {'Authorization':'Bearer '+token} if token else {}

@contextlib.asynccontextmanager
async def response(client, url, start, end, validator=None, *, anonymous=False, cooldowns=None, timing=None):
    source_url = url
    origin = urlsplit(url).netloc
    cooldowns = {} if cooldowns is None else cooldowns
    for _ in range(9):
        endpoint = urlsplit(url).netloc
        until = max(cooldowns.get(endpoint, 0.0), cooldowns.get(source_url, 0.0))
        if until > time.monotonic():
            raise SourceBusy(None, until)
        if isinstance(getattr(getattr(client, "connector", None), "_resolver", None), PublicResolver):
            check_url(url)
        if urlsplit(url).scheme != 'https' and not (client is not None and urlsplit(url).hostname=='127.0.0.1'):
            raise ValueError('HTTPS source required')
        async with client.get(url,headers={**(headers_for(url) if not anonymous and urlsplit(url).netloc == origin else {}),**({'If-Range':validator} if validator else {}),'Range':f'bytes={start}-{end}','Accept-Encoding':'identity'},allow_redirects=False,trace_request_ctx=timing) as r:
            if r.status in (301,302,303,307,308):
                url=urljoin(url,r.headers['Location'])
                continue
            if r.status in (429,503):
                until = time.monotonic() + retry_delay(r.headers.get("Retry-After", "1"))
                cooldowns[endpoint] = cooldowns[source_url] = max(cooldowns.get(endpoint, 0.0), until)
                raise SourceBusy(r.status, cooldowns[endpoint])
            if r.status==401 and urlsplit(url).netloc in ('civitai.com','civitai.red'):
                raise CivitaiUnauthorized('HTTP 401: check CIVITAI_TOKEN secret binding and access to the requested file ID')
            if r.status!=206 or r.headers.get('Content-Encoding','identity')!='identity':
                raise OSError(f'expected identity-encoded HTTP 206, received {r.status}')
            yield r
            return
    raise OSError('redirect limit')

class InstallIssue(ValueError):
    """Operator-facing message containing no credentials or request URLs."""


async def character(client):
    url=character_url(os.environ)
    if not url:return
    try:
        u=urlsplit(url)
    except ValueError:
        raise InstallIssue('CHARACTER_LORA_URL must be a valid HTTPS file URL') from None
    name=os.getenv('CHARACTER_LORA_FILENAME') or unquote(u.path.rsplit('/',1)[-1])
    if not re.fullmatch(r'[\w-][\w .-]{0,180}\.safetensors',name) or u.scheme!='https' or u.username or u.password:
        raise InstallIssue('Check CHARACTER_LORA_URL (plain HTTPS URL) and CHARACTER_LORA_FILENAME (plain .safetensors basename, or unset)')
    digest=os.getenv('CHARACTER_LORA_SHA256','').lower()
    size=None
    if u.netloc=='huggingface.co':
        m=re.fullmatch(r'/([^/]+/[^/]+)/(?:resolve|blob)/([^/]+)/(.+)',u.path)
        if not m:raise InstallIssue('Use an HF file URL containing /resolve/REVISION/filename.safetensors')
        repo,rev,path=m.groups()
        token=os.environ.get('HF_TOKEN','').strip()
        if token.startswith('{{'):
            raise InstallIssue('HF_TOKEN is an unresolved RunPod secret reference')
        # Read identity directly from the file endpoint when available. This also
        # avoids requiring a repository-wide listing for a private file.
        direct=f'https://huggingface.co/{repo}/resolve/{rev}/{path}'
        commit=actual=None
        async with client.head(direct,headers=headers_for(direct),allow_redirects=False) as r:
            if r.status in (200,301,302,303,307,308):
                commit=r.headers.get('X-Repo-Commit','')
                actual=r.headers.get('X-Linked-Etag','').strip('"').lower()
                total=r.headers.get('X-Linked-Size','')
                size=int(total) if total.isdecimal() else None
        if not (commit and re.fullmatch('[a-f0-9]{40}',commit) and actual and re.fullmatch('[a-f0-9]{64}',actual) and size):
            api='https://huggingface.co/api/models/'+repo+'/revision/'+rev+'?blobs=true'
            async with client.get(api,headers=headers_for(api),auto_decompress=True,allow_redirects=False) as r:
                if r.status!=200:
                    hint='check HF availability and the repository revision'
                    if r.status in (401,403,404):
                        hint = ('verify the bound HF_TOKEN can read the exact private repo and check the revision'
                                if token else 'set HF_TOKEN to a RunPod secret with read access to the private repo')
                    raise InstallIssue(f'Character identity lookup HTTP {r.status}: {hint}')
                data=await r.json()
            entry=next((f for f in data.get('siblings',[]) if f.get('rfilename')==unquote(path)),None)
            if not entry:raise InstallIssue('Character file path was not found at the requested HF revision')
            actual=(entry.get('lfs') or {}).get('sha256','')
            commit=data.get('sha','');size=entry.get('size')
            if not (re.fullmatch('[a-f0-9]{40}',commit) and re.fullmatch('[a-f0-9]{64}',actual) and isinstance(size,int) and size>0):
                raise InstallIssue('HF metadata did not provide the commit, file size and LFS SHA-256 needed for verification')
        if digest and digest!=actual:raise InstallIssue('CHARACTER_LORA_SHA256 conflicts with the HF file digest')
        digest=actual
        url=f"https://huggingface.co/{repo}/resolve/{commit}/{path}"
    if not re.fullmatch('[a-f0-9]{64}',digest):raise InstallIssue('A non-HF URL needs CHARACTER_LORA_SHA256; for HF use a huggingface.co file URL')
    folder = "loras/" if name == "mila-volkov.safetensors" else "loras/character/"
    return dict(destination=folder+name,bytes=size,sha256=digest,urls=[url])

def sync_piece(target):
    with target.open('r+b') as written:
        os.fsync(written.fileno())


async def move_piece(client, a, target, start, end, index, sources, offsets, checkpoint=None, extra_slots=None, first_payload=None, cooldowns=None):
    if checkpoint is None:
        received = target.stat().st_size if target.exists() else 0
    else:
        received = direct_stage.read_cursor(checkpoint, end-start+1)
    cooldowns = {} if cooldowns is None else cooldowns
    durable = received
    if received>end-start+1:raise ValueError('Oversize retained piece')
    offsets[index]=received
    for attempt in range(RETRIES):
        if start+received>end:return
        offset = attempt % len(sources)
        ordered = sources[offset:] + sources[:offset]
        now = time.monotonic()
        ready_at = {url: max(cooldowns.get(url, 0.0), cooldowns.get(urlsplit(url).netloc, 0.0))
                    for url in ordered}
        source = next((url for url in ordered if ready_at[url] <= now), None)
        if source is None:
            source = min(ordered, key=ready_at.__getitem__)
            await asyncio.sleep(max(0.0, ready_at[source] - now))
        cursor=start+received
        try:
            slot = contextlib.nullcontext()
            if isinstance(extra_slots, RangeScheduler):
                slot = extra_slots.slot(a.get("id", a["destination"]))
            elif index and extra_slots is not None:
                slot = extra_slots
            queued_at = time.monotonic()
            timing = {"connector_wait": 0.0} if first_payload is not None else None

            async with contextlib.AsyncExitStack() as transfer:
                await transfer.enter_async_context(slot)
                admitted_at = time.monotonic()
                r = await transfer.enter_async_context(response(
                    client, source, cursor, end, a.get("_etags", {}).get(source),
                    anonymous=source in a.get("anonymous_urls", ()), cooldowns=cooldowns, timing=timing))
                tag=a.get("_etags",{}).get(source)
                if tag and r.headers.get("ETag")!=tag:raise OSError("source validator changed")
                expected=f"bytes {cursor}-{end}/{a['bytes']}"
                if r.headers.get('Content-Range')!=expected:raise OSError('Content-Range mismatch')
                interval=min(1.0, WINDOW/4)
                history=deque([(time.monotonic(),received)])
                tick=history[0][0]+interval
                with target.open("r+b" if checkpoint else "ab",buffering=0) as out:
                    while start+received<=end:
                        length=min(CHUNK,end-start-received+1)
                        read=asyncio.create_task(r.content.read(length))
                        try:
                            while True:
                                done,_=await asyncio.wait([read],timeout=max(0,tick-time.monotonic()))
                                if done:
                                    block=read.result()
                                    if not block:raise OSError('early EOF')
                                    if first_payload is not None and first_payload[index] is None:
                                        first_payload[index] = (admitted_at - queued_at, timing["connector_wait"],
                                                                time.monotonic() - admitted_at)
                                    if checkpoint:
                                        direct_stage.write_at(out, start+received, block)
                                        n = len(block)
                                    else:
                                        n = out.write(block)
                                    received += n
                                    offsets[index] = received
                                    if n!=len(block):raise OSError('short write')
                                    if checkpoint and received-durable >= direct_stage.CHECKPOINT_BYTES:
                                        await direct_stage.finish_disk_operation(
                                            direct_stage.checkpoint_range, target, checkpoint, received)
                                        durable = received
                                now=time.monotonic()
                                if now>=tick:
                                    history.append((now,received))
                                    while len(history)>1 and history[1][0]<=now-WINDOW:
                                        history.popleft()
                                    then,prior=history[0]
                                    elapsed = now - then
                                    if start + received <= end and elapsed >= WINDOW:
                                        speed = (received - prior) / elapsed
                                        target_rate = RATE
                                        if speed < target_rate:
                                            raise TimeoutError(f"slow over {elapsed:.1f}s, {speed/1e6:.1f} MB/s below {target_rate/1e6:.1f} MB/s minimum")
                                    tick=now+interval
                                if done:break
                        finally:
                            if not read.done():
                                read.cancel()
                                with contextlib.suppress(asyncio.CancelledError):await read
        except (OSError,aiohttp.ClientError,TimeoutError) as exc:
            if checkpoint and received > durable:
                await direct_stage.finish_disk_operation(
                    direct_stage.checkpoint_range, target, checkpoint, received)
                durable = received
            reason = str(exc) if isinstance(exc, SourceBusy) or (isinstance(exc, TimeoutError) and str(exc).startswith("slow over ")) else type(exc).__name__
            next_host = urlsplit(sources[(attempt+1) % len(sources)]).hostname
            log(f"{Path(a['destination']).name} piece {index+1} reconnect at {start+received} via {next_host} ({reason}); retaining bytes")
            if attempt+1 < RETRIES:
                await asyncio.sleep(min(5,attempt) + random.random()/4)
        else:
            if checkpoint:
                if received > durable:
                    await direct_stage.finish_disk_operation(
                        direct_stage.checkpoint_range, target, checkpoint, received)
            else:
                await asyncio.to_thread(sync_piece, target)
            return
    raise RuntimeError('Range retry limit; supply a same-SHA-256 range-capable mirror for '+a['destination'])

def verify(path,a,digest=None):
    if not path.is_file() or path.stat().st_size!=a['bytes']:return False
    if digest is None:
        with path.open('rb') as f:
            digest = hashlib.file_digest(f,'sha256').hexdigest()
    if digest != a['sha256']:return False
    if not a['destination'].lower().endswith('.safetensors'):return True
    from safetensors import safe_open
    with safe_open(str(path),framework='np') as f:return bool(f.keys())

async def install(client,a,root,extra_slots=None,cooldowns=None):
    import fcntl
    dest=root/'models'/a['destination']
    dest.parent.mkdir(parents=True,exist_ok=True)
    lockdir=root/'.model-staging'/hashlib.sha256(a['destination'].encode()).hexdigest()
    lockdir.mkdir(parents=True,exist_ok=True)
    with (lockdir/'install.lock').open('ab') as lock:
        await asyncio.to_thread(fcntl.flock,lock,fcntl.LOCK_EX)
        await locked(client,a,dest,lockdir,extra_slots,cooldowns)

async def locked(client,a,dest,lockdir,extra_slots=None,cooldowns=None):
    cooldowns = {} if cooldowns is None else cooldowns
    tic=time.monotonic()
    offsets=[]
    size=a.get('bytes')
    phase = 'checking cached file and sources'
    assembled_bytes = 0
    async def report():
        prev=0;last=tic
        while True:
            await asyncio.sleep(INTERVAL)
            now=time.monotonic();cur=sum(offsets)
            total=f'{size/1e6:.1f}' if size else '?'
            speed = max(0, cur - prev) / (now - last) / 1e6
            progress = f'{dest.name}: {cur/1e6:.1f}/{total} MB, {speed:.1f} MB/s'
            if phase in ('assembling and hashing', 'hashing staged file'):
                log(f'{progress} | {phase} {assembled_bytes/1e6:.1f}/{total} MB')
            elif phase != 'downloading':
                log(f'{progress} | {phase}')
            else:
                log(progress)
            prev=cur;last=now
    monitor=asyncio.create_task(report())
    try:
        if size and await asyncio.to_thread(verify,dest,a):
            log('Cached and verified '+dest.name);return
        sources=[]
        primary_token = a.get('primary_token')
        pending_probes = deque(enumerate(a['urls']))
        deferred_probes = {}
        probe_deadline = time.monotonic() + PROBE_RETRY_WINDOW
        retry_counts = {}
        while pending_probes or (not sources and deferred_probes):
            if pending_probes:
                index, url = pending_probes.popleft()
            else:
                probe = min(deferred_probes, key=deferred_probes.get)
                retry_at = deferred_probes.pop(probe)
                if retry_at >= probe_deadline:
                    break
                await asyncio.sleep(max(0.0, retry_at - time.monotonic()))
                if time.monotonic() >= probe_deadline:
                    break
                index, url = probe
            if index == 0 and primary_token and not os.getenv(primary_token, '').strip():
                log(f'{dest.name}: set {primary_token} to enable the primary source; checking any verified alternates')
                continue
            try:
                offset=1 if primary_token or a.get('range_check')=='requires_pod_auth' else 0
                slot = (extra_slots.slot(a.get("id", a["destination"])) if isinstance(extra_slots, RangeScheduler)
                        else contextlib.nullcontext())
                async with slot, response(client, url, offset, offset,
                                    anonymous=url in a.get("anonymous_urls", ()), cooldowns=cooldowns) as r:
                    m=re.fullmatch(rf'bytes {offset}-{offset}/(\d+)',r.headers.get('Content-Range',''))
                    if m and (not size or int(m[1]) == size) and await r.content.readexactly(1):
                        size = int(m[1])
                        sources.append(url)
                        tag = r.headers.get('ETag','')
                        if tag.startswith('"') and tag.endswith('"'):
                            a.setdefault('_etags',{})[url] = tag
                        if index == 0 and a.get("verified_mirror_primary"):
                            # Recovery sources remain available to move_piece, which checks the range and final hash.
                            sources.extend(fallback for _, fallback in pending_probes)
                            break
            except (OSError,aiohttp.ClientError,asyncio.IncompleteReadError) as e:
                if isinstance(e, SourceBusy):
                    probe = (index, url)
                    attempt = retry_counts.get(probe, 0)
                    retry_counts[probe] = attempt + 1
                    deferred_probes[probe] = max(e.until, time.monotonic() + min(8, 2 ** min(attempt, 3)))
                reason=str(e) if type(e) in (OSError,CivitaiUnauthorized,SourceBusy) else type(e).__name__
                log(f'{dest.name}: range probe at {urlsplit(url).hostname} failed ({reason})')
        if not sources:
            if a.get("gated") and primary_token == "HF_TOKEN":
                raise InstallIssue(
                    "No compatible source for the gated Hugging Face file. "
                    "Accept the model terms on the publisherâ€™s repository and grant that accountâ€™s "
                    "RunPod HF_TOKEN read access to the repository, or restore a verified same-hash fallback"
                )
            raise RuntimeError("No compatible range source for " + dest.name + ". Supply a direct same-hash mirror")
        if sources[0] in a.get("anonymous_urls", ()):
            log(f"{dest.name}: using a verified public source without an authorization header")
        discovered_size = not a.get('bytes')
        a['bytes']=size
        if discovered_size and await asyncio.to_thread(verify,dest,a):
            log('Cached and verified '+dest.name);return
        requested = planned_range_count(a, size, os.getenv("MODEL_STREAMS_PER_LARGE_FILE"))
        stage, count, has_direct_resume = staging_layout(lockdir, a["sha256"], size, requested)
        if count != requested:
            log(f"{dest.name}: resuming existing {count}-piece layout (new transfers use {requested})")
        offsets.extend([0]*count)
        phase = 'downloading'
        log(f'Start {dest.name}: {size} bytes, {count} pieces from {urlsplit(sources[0]).hostname}')
        stage.mkdir(exist_ok=True)
        parts=[stage/f'piece-{i}' for i in range(count)]
        stage_mode = os.getenv("MODEL_MULTIPART_STAGE", "direct") or "direct"
        if stage_mode not in ("direct", "pieces"):
            raise InstallIssue("MODEL_MULTIPART_STAGE must be direct or pieces")
        use_direct = has_direct_resume or (
            count > 1 and size >= DIRECT_STAGE_MIN and stage_mode == "direct"
            and not any(piece.exists() for piece in parts)
        )
        if use_direct:
            partial = stage / "direct-stage" / "payload"
            partial.parent.mkdir(exist_ok=True)
            for directory in (lockdir.parent.parent, lockdir.parent, lockdir, stage):
                direct_stage.sync_directory(directory)
            await direct_stage.finish_disk_operation(direct_stage.prepare, partial, size)
            cursors = [partial.parent/f"range-{i}.cursor" for i in range(count)]
            log(f"{dest.name}: writing disjoint ranges into one staging file")
        else:
            cursors = [None]*count
        first_payload = [None] * count if size >= DIRECT_STAGE_MIN else None
        jobs = [move_piece(client, a, partial if use_direct else part, size*i//count,
                           size*(i+1)//count-1, i, sources, offsets, cursors[i], extra_slots, first_payload, cooldowns)
                for i, part in enumerate(parts)]
        statuses=await asyncio.gather(*jobs,return_exceptions=True)
        errors=[s for s in statuses if isinstance(s,Exception)]
        if errors:raise ExceptionGroup("Incomplete pieces",errors)
        network_elapsed = time.monotonic() - tic
        if first_payload:
            seen = [sample for sample in first_payload if sample is not None]
            if seen:
                queue, connector_wait, request = map(max, zip(*seen))
                log(f"{dest.name}: first payload on {len(seen)}/{count} ranges, "
                    f"max slot wait {queue:.2f}s, max connector wait {connector_wait:.2f}s, "
                    f"max admitted-to-first-byte {request:.2f}s")
        if use_direct:
            for i, cursor in enumerate(cursors):
                length = size*(i+1)//count - size*i//count
                if direct_stage.read_cursor(cursor, length) != length:
                    raise InstallIssue("Direct-stage range is missing a complete durable cursor")
            phase = "hashing staged file"
        else:
            phase = 'assembling and hashing' if count > 1 else 'verifying SHA-256 and file format'
        log(f'{dest.name}: all {size/1e6:.1f} MB received; {phase}')

        def publish():
            nonlocal assembled_bytes
            candidate = parts[0]
            digest = None
            if use_direct:
                candidate = partial
                hash_started = time.monotonic()
                with partial.open("rb") as file:
                    hash_state = hashlib.sha256()
                    while block := file.read(4 * 1024**2):
                        hash_state.update(block)
                        assembled_bytes += len(block)
                    digest = hash_state.hexdigest()
                log(f"{dest.name}: staged SHA-256 pass took {time.monotonic()-hash_started:.1f}s")
            elif count > 1:
                hash_state = hashlib.sha256()
                candidate = stage / 'assembled'
                with candidate.open('wb') as out:
                    for piece in parts:
                        with piece.open('rb') as src:
                            while block := src.read(4 * 1024**2):
                                if out.write(block) != len(block):
                                    raise OSError('Short assembly write')
                                hash_state.update(block)
                                assembled_bytes += len(block)
                    out.flush()
                    os.fsync(out.fileno())
                digest = hash_state.hexdigest()
            publish_started = time.monotonic()
            if not verify(candidate,a,digest):
                log(f'{dest.name}: SHA-256, length or Safetensors validation failed; preserving staged version')
                raise ValueError('Integrity failed; retained pieces for '+dest.name)
            os.replace(candidate,dest)
            if use_direct:
                direct_stage.sync_directory(dest.parent)
                for cursor in cursors:
                    cursor.unlink(missing_ok=True)
                direct_stage.sync_directory(partial.parent)
                log(f"{dest.name}: format validation and publication took {time.monotonic()-publish_started:.1f}s")
            else:
                for part in parts:
                    part.unlink(missing_ok=True)
        await direct_stage.finish_disk_operation(publish)
        log(f'Installed and verified {dest.name} (transfer {network_elapsed:.1f}s, finalization {time.monotonic()-tic-network_elapsed:.1f}s)')
    finally:
        monitor.cancel()
        with contextlib.suppress(asyncio.CancelledError):await monitor

def setting(name, default, maximum):
    value = os.getenv(name, str(default))
    if not value.isascii() or not value.isdecimal() or len(value) > 8 or not 1 <= int(value) <= maximum:
        raise InstallIssue(f"{name} must be a whole number from 1 to {maximum}")
    return int(value)


def enabled_assets(assets, env):
    return [a for a in assets if (not a.get("requires_token") or env.get(a["requires_token"], "").strip())
            and (not a.get("enable_env") or env.get(a["enable_env"], "").strip() == "1")]


async def main():
    root = Path(os.environ["COMFYUI_ROOT"])
    manifest_bytes = MANIFEST.read_bytes()
    manifest = json.loads(manifest_bytes)
    log(f"Model manifest SHA-256: {hashlib.sha256(manifest_bytes).hexdigest()} ({len(manifest)} fixed files)")
    assets = enabled_assets(manifest, os.environ)
    fixed = {asset["destination"]: asset["sha256"] for asset in assets}
    for asset in manifest:
        if asset not in assets:
            log(f"Skipped {Path(asset['destination']).name}: {(asset.get('requires_token') or asset['enable_env'])} is unset or disabled")
    if not character_url(os.environ):
        log("Mila not scheduled. Add the exact character file or disable Mila in both saved LoRA loaders.")
    for asset in assets:
        for url in asset["urls"]:
            check_url(url)
    enabled = bool(character_url(os.environ))
    if enabled:
        check_url(os.environ["CHARACTER_LORA_URL"].strip())
    count = len(assets)+int(enabled)
    workers = setting("MODEL_DOWNLOAD_WORKERS",max(1,count),32)
    cap = os.getenv("MODEL_STREAMS_PER_LARGE_FILE")
    fixed_ranges = sum(planned_range_count(asset, asset["bytes"], cap) for asset in assets)
    character_budget = MODEL_CONNECTION_CEILING - fixed_ranges
    if character_budget < int(enabled):
        raise InstallIssue("The model range plan exceeds 96 connections. Review the asset manifest or lower MODEL_STREAMS_PER_LARGE_FILE")
    maximum = setting("MODEL_MAX_CONNECTIONS", MODEL_CONNECTION_CEILING, MODEL_CONNECTION_CEILING)
    per_origin = setting("MODEL_MAX_CONNECTIONS_PER_ORIGIN",maximum,maximum)
    timeout = setting("MODEL_TRANSFER_TIMEOUT",3600,86400)
    slots = asyncio.Semaphore(workers)
    # All fixed-file probes and payload ranges are eligible immediately. Skip
    # the warm-up reserve so a waiting transfer can use every idle slot.
    extra_slots = RangeScheduler(
        maximum,
        {asset.get("id") for asset in assets} & PRIORITY_ASSETS,
        grace=0,
    )
    cooldowns = {}
    resolver = PublicResolver()
    connector = aiohttp.TCPConnector(limit=maximum,limit_per_host=per_origin,resolver=resolver,force_close=True)
    async with aiohttp.ClientSession(connector=connector, cookie_jar=aiohttp.DummyCookieJar(),
            timeout=aiohttp.ClientTimeout(total=None,sock_connect=10,sock_read=15),auto_decompress=False,trace_configs=[connection_trace()]) as client:
        async def task(asset):
            label = asset["destination"] if asset else "character"
            try:
                async with slots:
                    row = asset if asset else await character(client)
                    if asset is None:
                        row["max_parallel_ranges"] = min(2, character_budget)
                        if row["bytes"]:
                            planned = planned_range_count(row, row["bytes"], cap)
                            log(f"Range plan with character: {fixed_ranges + planned}/{MODEL_CONNECTION_CEILING} "
                                f"fresh ranges ({planned} character)")
                    if asset is None and row["destination"] in fixed:
                        if row["sha256"] != fixed[row["destination"]]:
                            raise InstallIssue("The optional character conflicts with a fixed model filename. Use CHARACTER_LORA_FILENAME to give the optional character a unique name")
                        log(f"{Path(row['destination']).name}: already scheduled as a fixed model")
                    else:
                        await install(client,row,root,extra_slots,cooldowns)
                    if asset is None:
                        state = root/".model-staging/character-selection.json"
                        temporary = state.with_suffix(".tmp")
                        temporary.write_text(json.dumps(row["destination"]))
                        temporary.replace(state)
                return True
            except Exception as exc:
                reason = str(exc) if isinstance(exc,InstallIssue) else type(exc).__name__
                log(f"FAILED {label}: {reason}. See preceding transfer diagnostics.")
                return False
        log(f"Enabled files: {count}; workers: {workers}; sockets: {maximum} total, {per_origin} per host")
        log(f"Fixed range plan: {fixed_ranges}/{MODEL_CONNECTION_CEILING} fresh ranges"
            + (f"; up to {min(2, character_budget)} for the character" if enabled else ""))
        log("All enabled model files queued at startup. Ready ranges reuse freed request slots.")
        async with asyncio.timeout(timeout), asyncio.TaskGroup() as group:
            jobs = [group.create_task(task(asset)) for asset in assets]
            if enabled:
                jobs.append(group.create_task(task(None)))
        results = [job.result() for job in jobs]
        if not all(results):
            raise SystemExit("Model installation incomplete")
    log("All configured weights verified")


if __name__=="__main__":
    try:
        asyncio.run(main())
    except InstallIssue as exc:
        raise SystemExit(str(exc)) from None
    except TimeoutError:
        raise SystemExit("Installer transfer deadline reached. Partial ranges retained.") from None
