"""Check the release's connection budget and no-reservation queue policy."""
import asyncio
import json
from pathlib import Path
import unittest

from aiohttp import ClientSession, TCPConnector, web

from setup_models import RangeScheduler, PRIORITY_ASSETS, planned_range_count


class QueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_every_fixed_range_reaches_a_real_connector(self):
        assets = json.loads((Path(__file__).resolve().parents[1] / "manifest/assets.lock.json").read_bytes())
        counts = {r["id"]:planned_range_count(r,r["bytes"],None) for r in assets}
        self.assertEqual(sum(counts.values()),52)
        counts["character"] = 2
        all_arrived = asyncio.Event()
        scheduler = RangeScheduler(96,PRIORITY_ASSETS,grace=0)
        arrivals = 0

        async def handle(_):
            nonlocal arrivals
            arrivals += 1
            if arrivals == 54:
                all_arrived.set()
            await all_arrived.wait()
            return web.Response(body=b"x")

        app = web.Application()
        app.router.add_get("/",handle)
        runner = web.AppRunner(app)
        await runner.setup()
        try:
            site = web.TCPSite(runner,"127.0.0.1",0)
            await site.start()
            port = runner.addresses[0][1]
            async with ClientSession(connector=TCPConnector(limit=96,limit_per_host=96)) as client:
                async def fetch(key):
                    async with scheduler.slot(key), client.get(f"http://127.0.0.1:{port}/") as response:
                        self.assertEqual(await response.read(),b"x")

                async with asyncio.timeout(10), asyncio.TaskGroup() as group:
                    for key,count in counts.items():
                        for _ in range(count):
                            group.create_task(fetch(key))
        finally:
            all_arrived.set()
            await runner.cleanup()
        self.assertEqual(arrivals,54)

    async def test_waiting_file_uses_a_freed_slot_before_priority_is_ready(self):
        scheduler = RangeScheduler(1,PRIORITY_ASSETS,grace=0)

        async def get_slot():
            async with scheduler.slot("candid-snap"):
                self.assertEqual(scheduler.active.total(),1)

        async with scheduler.slot("vae"):
            waiting = asyncio.create_task(get_slot())
            await asyncio.sleep(0)
            self.assertFalse(waiting.done())
        await asyncio.wait_for(waiting,timeout=1)
        self.assertFalse(scheduler.pending)


if __name__ == "__main__":
    unittest.main()
