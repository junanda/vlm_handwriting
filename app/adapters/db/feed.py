"""Page changes as they happen. A trigger on `pages` sends NOTIFY; one connection per API process listens
and passes each change to every open browser stream."""

import asyncio
import json

QUEUE_MAX = 200


class PageFeed:
    def __init__(self, pool):
        self.pool = pool
        self.queues: set[asyncio.Queue] = set()
        self.conn = None
        self.channel = ""
        self.lock = asyncio.Lock()
        self.tasks: set[asyncio.Task] = set()

    async def subscribe(self) -> asyncio.Queue:
        """A queue of changes. None in the queue means the feed was interrupted: reconnect and reload."""
        async with self.lock:
            if self.conn is None:
                conn = await self.pool.acquire()
                try:
                    self.channel = "ocr_pages_" + await conn.fetchval("SELECT current_schema()")
                    await conn.add_listener(self.channel, self._changed)
                    conn.add_termination_listener(self._lost)
                except BaseException:
                    await self.pool.release(conn)
                    raise
                self.conn = conn
            q = asyncio.Queue(QUEUE_MAX)
            self.queues.add(q)
            return q

    @staticmethod
    async def next(q: asyncio.Queue, timeout_s: float) -> dict | None:
        return await asyncio.wait_for(q.get(), timeout_s)

    def unsubscribe(self, q: asyncio.Queue) -> None:
        """Not a coroutine: when a browser disconnects its request is cancelled, and any await in there
        would be cancelled too, leaving the connection out of the pool for good."""
        self.queues.discard(q)
        self._later(self._release_if_unused())

    async def close(self) -> None:
        self._interrupt()
        await self._release_if_unused()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    async def _release_if_unused(self) -> None:
        async with self.lock:
            if not self.queues:
                await self._release()

    def _later(self, coro) -> None:
        task = asyncio.ensure_future(coro)
        self.tasks.add(task)  # asyncio only keeps a weak reference
        task.add_done_callback(self.tasks.discard)

    async def _release(self) -> None:
        conn, self.conn = self.conn, None
        if conn is None:
            return
        if not conn.is_closed():
            conn.remove_termination_listener(self._lost)
            await conn.remove_listener(self.channel, self._changed)
        await self.pool.release(conn)

    def _changed(self, _conn, _pid, _channel, payload: str) -> None:
        change = json.loads(payload)
        for q in list(self.queues):
            try:
                q.put_nowait(change)
            except asyncio.QueueFull:  # a browser that stopped reading; it reloads after reconnecting
                self._end(q)

    def _lost(self, _conn) -> None:
        self._interrupt()
        conn, self.conn = self.conn, None
        if conn is not None:
            self._later(self.pool.release(conn))

    def _interrupt(self) -> None:
        for q in list(self.queues):
            self._end(q)

    def _end(self, q: asyncio.Queue) -> None:
        self.queues.discard(q)
        while not q.empty():
            q.get_nowait()
        q.put_nowait(None)
