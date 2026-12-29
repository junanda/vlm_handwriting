"""Queue worker: consumes page IDs from RabbitMQ and runs the per-page pipeline.

    uv run python -m app.entrypoints.worker

Concurrency is the channel prefetch (WORKER_MAX_JOBS): RabbitMQ hands this worker no more unacked
pages than that. A message is acked only after the page's outcome is stored, so if the worker dies
mid-page RabbitMQ delivers the page again.

Outcomes:
  - inference server unreachable: retried with backoff for up to RUNTIME_WAIT_H, without using up
    JOB_MAX_TRIES, then failed (red);
  - error caused by the page (unreadable file, bug): retried up to JOB_MAX_TRIES, then failed (red);
  - page longer than PAGE_TIMEOUT_S (a repetition loop, for example): done/red for manual review;
  - PostgreSQL unreachable: the message goes back to the queue after a pause.

A timed-out page's model call keeps running in its thread until VLM_TIMEOUT_S ends it. Keep
VLM_TIMEOUT_S x calls per page <= PAGE_TIMEOUT_S so it cannot overlap the next page on the GPU.
"""

import asyncio
import json
import logging
import os
import signal
import socket
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import partial

import aio_pika
from aio_pika.abc import AbstractIncomingMessage

from ..adapters import broker, clock
from ..adapters.db import audit, events, pages
from ..adapters.db import model_config as config_store
from ..adapters.db.connection import connect
from ..adapters.vlm import VLMClient
from ..config import Settings, get_settings, model_settings
from ..domain.events import ERROR, INFO, WARNING, no_note
from ..domain.jobs import in_window, parse_window, retry_delay_s
from ..services import model_config
from ..services.pipeline import process_page

log = logging.getLogger("ocr.worker")
_UNSET = object()
GATE_NAMES = {"green": "hijau", "yellow": "kuning", "red": "merah"}
read_page = partial(process_page, make_reader=VLMClient)


@dataclass
class Outcome:
    result: str  # review gate, "failed", "retry" or "skipped"
    priority: str = "normal"
    retry_delay_s: float = 0


async def run_page(s: Settings, pool, process, page_id: str, redelivered: bool = False) -> Outcome:
    config = await model_config.effective(pool, s)
    s = config.settings
    rec = await pages.claim(pool, page_id, redelivered, config.version)
    if rec is None:
        return Outcome("skipped")  # finished already, or another delivery is processing it
    prio, loop, reading = rec["priority"], asyncio.get_running_loop(), True

    async def event(stage: str, duration_s: float | None = None, level: str = INFO, message: str = "") -> None:
        await events.record(pool, page_id, rec["profile"], stage, level=level, message=message, duration_s=duration_s,
                            attempt=rec["attempts"])

    def note(*args) -> None:
        """Called by the pipeline in its thread; waits so the events keep their order."""
        if reading:  # a page past its time limit may still be running
            with suppress(Exception):
                asyncio.run_coroutine_threadsafe(event(*args), loop).result(5)

    await event("started")

    async def give_up_or_retry(reason: str, runtime_down: bool) -> Outcome:
        kind = "server inferensi tidak bisa dihubungi" if runtime_down else reason.split(":")[0]
        if runtime_down:
            waited_h = (datetime.now(timezone.utc) - rec["created_at"]).total_seconds() / 3600
            if waited_h < s.runtime_wait_h:
                await pages.requeue(pool, page_id, f"{reason} (dicoba lagi)")
                delay = retry_delay_s(rec["attempts"])
                await event("retry", level=WARNING, message=f"{kind}; dicoba lagi dalam {delay:g} detik")
                return Outcome("retry", prio, delay)
        else:
            errors = rec["error_count"] + 1
            if errors < s.max_tries:
                await pages.requeue(pool, page_id, f"{reason} (dicoba lagi)", error_count=errors)
                delay = retry_delay_s(errors)
                await event("retry", level=WARNING, message=f"{kind}; dicoba lagi dalam {delay:g} detik")
                return Outcome("retry", prio, delay)
        await pages.finish(pool, page_id, status=pages.FAILED, gate="red", error=reason)
        await event("failed", level=ERROR, message=kind)
        return Outcome(pages.FAILED, prio)

    try:
        envelope = await asyncio.wait_for(asyncio.to_thread(process, rec["path"], rec["profile"], s, note),
                                          s.page_timeout_s)
    except TimeoutError:
        reading = False
        reason = f"melebihi batas waktu {s.page_timeout_s:.0f} s per halaman"
        await pages.finish(pool, page_id, status=pages.DONE, gate="red", error=reason,
                           review_reasons=[f"(proses): {reason}"])
        await event("failed", s.page_timeout_s, ERROR, reason)
        return Outcome("red", prio)
    except asyncio.CancelledError:
        reading = False
        await pages.requeue(pool, page_id, None)  # shutting down: the unacked message is redelivered
        raise
    except Exception as e:
        log.exception("page %s failed", page_id)
        return await give_up_or_retry(f"{type(e).__name__}: {e}", runtime_down=False)

    if envelope["quality"].get("retryable"):
        return await give_up_or_retry("server inferensi tidak bisa dihubungi", runtime_down=True)

    meta = envelope["document_metadata"]
    await pages.finish(pool, page_id, status=pages.DONE, gate=meta["review_gate"],
                       review_reasons=meta["review_reasons"], latency_s=envelope["quality"]["latency_s"],
                       result=envelope, ocr_confidence=envelope["quality"].get("ocr_confidence"))
    await event("done", envelope["quality"]["latency_s"],
                message=f"{GATE_NAMES[meta['review_gate']]}, {len(meta['review_reasons'])} hal perlu dicek")
    return Outcome(meta["review_gate"], prio)


async def run_config_test(s: Settings, pool, process, test) -> None:
    """Read one stored page with settings that are not in use yet. Only the trial's own row is written."""
    async def failed(why: str) -> None:
        await config_store.finish_test(pool, test["test_id"], error=why)

    try:
        page = await pages.get_page(pool, str(test["page_id"]))
        if page is None or page["photo_deleted_at"]:
            return await failed("foto halaman ini sudah dihapus")
        envelope = await asyncio.wait_for(
            asyncio.to_thread(process, page["path"], page["profile"], model_config.apply(s, test["settings"]), no_note),
            s.page_timeout_s)
    except TimeoutError:
        await failed(f"melebihi batas waktu {s.page_timeout_s:.0f} detik per halaman")
    except asyncio.CancelledError:
        await failed("worker berhenti sebelum uji selesai")
        raise
    except model_config.ConfigError as e:
        await failed(str(e))
    except Exception as e:
        log.exception("trial %s failed", test["test_id"])
        await failed(f"halaman tidak bisa dibaca ({type(e).__name__})")
    else:
        if envelope["quality"].get("retryable"):
            await failed("server model tidak bisa dihubungi atau menolak permintaan")
        else:
            await config_store.finish_test(pool, test["test_id"], result=envelope)


class Worker:
    def __init__(self, s: Settings, pool, process=read_page, *, tick_s: float = 5,
                 sweep_every_s: float = 60, grace_s: float = 25):
        self.s, self.pool, self.process = s, pool, process
        self.window = parse_window(s.schedule_window)
        self.tick_s, self.sweep_every_s, self.grace_s = tick_s, sweep_every_s, grace_s
        self.inflight: set[asyncio.Task] = set()
        self.stopping = asyncio.Event()
        self.consumer_tag: str | None = None
        self.clock_check = clock.check
        self.clock_synced = _UNSET
        self.connection = self.channel = self.queue = None
        self.worker_id = f"{socket.gethostname()}:{os.getpid()}"
        self.current: set[str] = set()
        # Pages and trials share the model server, so together they stay within WORKER_MAX_JOBS.
        self.slots = asyncio.Semaphore(s.worker_max_jobs)
        self.trial: asyncio.Task | None = None

    def stop(self) -> None:
        self.stopping.set()

    async def on_message(self, message: AbstractIncomingMessage) -> None:
        task = asyncio.current_task()
        self.inflight.add(task)
        try:
            async with self.slots:
                await self.handle(message)
        finally:
            self.inflight.discard(task)

    async def handle(self, message: AbstractIncomingMessage) -> None:
        try:
            page_id = json.loads(message.body)["page_id"]
        except (ValueError, KeyError, TypeError):
            log.error("dropping malformed message %r", message.body[:200])
            await message.reject(requeue=False)
            return
        self.current.add(page_id)
        try:
            out = await run_page(self.s, self.pool, self.process, page_id, bool(message.redelivered))
            if out.result == "retry":
                await broker.publish(self.channel, self.s.queue_name, page_id, out.priority,
                                     self.s.retry_steps_s, out.retry_delay_s)
            log.info("page %s -> %s", page_id, out.result)
            await message.ack()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("page %s: storage or broker error, returning it to the queue", page_id)
            await asyncio.sleep(5)
            await message.nack(requeue=True)
        finally:
            self.current.discard(page_id)

    async def apply_window(self) -> None:
        open_now = in_window(self.window, datetime.now().astimezone())
        if open_now and self.consumer_tag is None:
            self.consumer_tag = await self.queue.consume(self.on_message)
            log.info("consuming %s", self.s.queue_name)
        elif not open_now and self.consumer_tag is not None:
            await self.queue.cancel(self.consumer_tag)
            self.consumer_tag = None
            log.info("outside SCHEDULE_WINDOW %s: paused", self.s.schedule_window)

    async def sweep(self) -> None:
        """Publish pages that were saved but never reached the queue."""
        for row in await pages.unpublished(self.pool, timedelta(seconds=self.sweep_every_s)):
            await broker.publish(self.channel, self.s.queue_name, str(row["page_id"]), row["priority"])
            await pages.mark_enqueued(self.pool, str(row["page_id"]))
            await events.record(self.pool, str(row["page_id"]), row["profile"], "queued", level=WARNING,
                                message="diantrekan ulang oleh worker")
            log.warning("published orphan page %s", row["page_id"])

    async def start_trial(self) -> None:
        """Trials run outside SCHEDULE_WINDOW too: an admin is waiting for the answer."""
        if (self.trial is None or self.trial.done()) and await config_store.test_waiting(self.pool):
            self.trial = asyncio.create_task(self.run_trial())
            self.inflight.add(self.trial)
            self.trial.add_done_callback(self.inflight.discard)

    async def run_trial(self) -> None:
        async with self.slots:
            test = await config_store.claim_test(self.pool)
            if test is not None:
                await run_config_test(self.s, self.pool, self.process, test)

    async def heartbeat(self) -> None:
        """For the dashboard only: failing to write it must not stop the worker from taking pages."""
        try:
            now = await model_config.effective(self.pool, self.s)
            config = {k: v["value"] for k, v in model_settings(now.settings).items()} | {"config_version": now.version}
            await events.heartbeat(self.pool, self.worker_id, sorted(self.current), config)
        except Exception:
            log.exception("heartbeat not recorded")

    async def watch_clock(self) -> None:
        """Audit-log the clock state at start and whenever it changes, so a reader of the log knows
        which periods have unreliable timestamps."""
        st = await asyncio.to_thread(self.clock_check, self.s.clock_max_offset_s)
        if st.synced == self.clock_synced:
            return
        first = self.clock_synced is _UNSET
        self.clock_synced = st.synced
        action = "clock_synced" if st.synced else "clock_unknown" if st.synced is None else "clock_unsynced"
        if st.synced is False:
            log.warning("server clock not synchronised: %s", st.detail)
        await audit.record(self.pool, "worker", action, detail=st.as_dict() | {"at_start": first})

    async def run(self) -> None:
        s = self.s
        self.connection = await aio_pika.connect_robust(s.amqp_url)
        self.channel = await self.connection.channel(publisher_confirms=True)
        await self.channel.set_qos(prefetch_count=s.worker_max_jobs)
        self.queue = await broker.declare(self.channel, s.queue_name, s.retry_steps_s)
        log.info("worker ready: queue=%s max_jobs=%d window=%s pipeline=%s model=%s", s.queue_name,
                 s.worker_max_jobs, s.schedule_window or "always", s.pipeline_mode,
                 f"{s.ocr_model} + {s.vlm_model}" if s.pipeline_mode == "pola2" else s.vlm_model)
        last_sweep, last_clock = 0.0, -float("inf")
        loop = asyncio.get_running_loop()
        try:
            while not self.stopping.is_set():
                try:
                    await self.heartbeat()
                    await self.apply_window()
                    await self.start_trial()
                    if loop.time() - last_sweep >= self.sweep_every_s:
                        await self.sweep()
                        last_sweep = loop.time()
                    if loop.time() - last_clock >= s.clock_check_s:
                        await self.watch_clock()
                        last_clock = loop.time()
                except Exception:
                    log.exception("housekeeping failed; trying again next tick")
                with suppress(TimeoutError):
                    await asyncio.wait_for(self.stopping.wait(), self.tick_s)
        finally:
            await self.shutdown()

    async def shutdown(self) -> None:
        if self.consumer_tag is not None:
            with suppress(Exception):
                await self.queue.cancel(self.consumer_tag)
            self.consumer_tag = None
        if self.inflight:
            log.info("waiting up to %.0f s for %d page(s)", self.grace_s, len(self.inflight))
            await asyncio.wait(self.inflight, timeout=self.grace_s)
        for t in list(self.inflight):
            t.cancel()
        await asyncio.gather(*self.inflight, return_exceptions=True)
        with suppress(Exception):
            await events.worker_stopped(self.pool, self.worker_id)
        if self.connection is not None:
            await self.connection.close()


async def serve(s: Settings | None = None) -> None:
    s = s or get_settings()
    # Self-consistency profiles make 2 model calls per page in Pola 1, 3 in Pola 2.
    calls = 3 if s.pipeline_mode == "pola2" else 2
    if s.vlm_timeout_s * calls > s.page_timeout_s:
        log.warning("VLM_TIMEOUT_S (%s) x %d calls > PAGE_TIMEOUT_S (%s): a stuck call may overlap the next page",
                    s.vlm_timeout_s, calls, s.page_timeout_s)
    while True:  # PostgreSQL or RabbitMQ may still be starting
        try:
            pool = await connect(s.database_url)
            break
        except OSError as e:
            log.warning("PostgreSQL unreachable (%s); retrying in 5 s", e)
            await asyncio.sleep(5)
    worker = Worker(s, pool)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, worker.stop)
    try:
        while not worker.stopping.is_set():
            try:
                await worker.run()
            except (OSError, aio_pika.exceptions.AMQPConnectionError) as e:
                log.warning("RabbitMQ unreachable (%s); retrying in 5 s", e)
                with suppress(TimeoutError):
                    await asyncio.wait_for(worker.stopping.wait(), 5)
    finally:
        await pool.close()


def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(serve())


if __name__ == "__main__":
    main()
