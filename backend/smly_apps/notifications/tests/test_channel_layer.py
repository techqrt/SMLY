"""The other socket tests use the in-memory layer. This one uses the Redis layer as deployed."""
import asyncio
import threading

from asgiref.sync import async_to_sync
from channels_redis.core import RedisChannelLayer
from django.conf import settings
from django.test import SimpleTestCase
from fakeredis import TcpFakeServer


class IdleSocketTests(SimpleTestCase):
    def test_a_wait_longer_than_the_blocking_pop_survives(self):
        server = TcpFakeServer(("127.0.0.1", 0), server_type="redis")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        host = {**settings.REDIS_CHANNEL_HOST, "address": f"redis://127.0.0.1:{server.server_address[1]}/0"}

        async def run():
            layer = RedisChannelLayer(hosts=[host])
            channel = await layer.new_channel()
            waiting = asyncio.ensure_future(layer.receive(channel))
            # Past one full blocking wait, when a client with the same timeout would have given up.
            await asyncio.sleep(layer.brpop_timeout + 2)
            self.assertFalse(waiting.done(), waiting.done() and waiting.exception())
            await layer.send(channel, {"type": "smly.event"})
            self.assertEqual((await asyncio.wait_for(waiting, 5))["type"], "smly.event")
            await layer.close_pools()

        async_to_sync(run)()
