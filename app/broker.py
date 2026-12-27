"""RabbitMQ topology and publishing.

    <queue>                main queue, durable, x-max-priority 10, messages carry only a page ID
    <queue>.retry.<N>s     one per RETRY_STEPS_S entry: no consumers, x-message-ttl N seconds, then
                           dead-lettered back to <queue> with the original priority

A delayed retry is published to the first step that is at least as long as the wanted delay. Fixed
steps are used because RabbitMQ only expires messages from the head of a queue: mixing TTLs in one
queue would let a long delay hold back short ones.
"""

import json

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractQueue, AbstractRobustChannel

HIGH, NORMAL = 9, 1
MAX_PRIORITY = 10


def retry_queue_name(queue: str, seconds: int) -> str:
    return f"{queue}.retry.{seconds}s"


def retry_step(steps: tuple[int, ...], delay_s: float) -> int:
    return next((s for s in sorted(steps) if s >= delay_s), max(steps))


MAIN_ARGS = {"x-max-priority": MAX_PRIORITY}


async def declare(channel: AbstractChannel, queue: str, steps: tuple[int, ...]) -> AbstractQueue:
    main = await channel.declare_queue(queue, durable=True, arguments=MAIN_ARGS)
    for s in steps:
        await channel.declare_queue(retry_queue_name(queue, s), durable=True, arguments={
            "x-message-ttl": s * 1000,
            "x-dead-letter-exchange": "",
            "x-dead-letter-routing-key": queue,
            "x-max-priority": MAX_PRIORITY,
        })
    return main


async def publish(channel: AbstractChannel, queue: str, page_id: str, priority: str,
                  steps: tuple[int, ...] = (), delay_s: float = 0) -> None:
    """Persistent message; returns once the broker confirms it (channel opened with publisher confirms)."""
    message = aio_pika.Message(
        json.dumps({"page_id": page_id}).encode(),
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        priority=HIGH if priority == "high" else NORMAL,
        message_id=page_id,
        content_type="application/json",
    )
    routing_key = retry_queue_name(queue, retry_step(steps, delay_s)) if delay_s > 0 else queue
    await channel.default_exchange.publish(message, routing_key=routing_key)


async def waiting(channel: AbstractChannel, queue: str) -> int:
    """Messages ready for delivery (not counting pages a worker is processing)."""
    # A robust channel answers passive declares from its cache, so the count would never change.
    # Re-declaring with the same arguments is idempotent and returns the live count.
    extra = {"robust": False} if isinstance(channel, AbstractRobustChannel) else {}
    q = await channel.declare_queue(queue, durable=True, arguments=MAIN_ARGS, **extra)
    return q.declaration_result.message_count or 0
