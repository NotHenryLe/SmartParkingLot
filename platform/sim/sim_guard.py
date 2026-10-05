"""The simulators' guard - plan 3, spec
docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md sections 6.3 and 7.

The mock and the Unity simulation publish as the same 14 node ids, so only one
may run. Before it starts, a simulator listens on spl/v1/node/+/health for 8 s.
A live heartbeat - delivered without the retain flag - from one of its own
nodes, saying online, means another simulator (or real hardware) is publishing
as that node. A retained heartbeat is a replay of the past and an offline one is
a node going away; neither counts. Unity's twin of this is Guard.cs.

The mock does not exit when it hears one: it says why it is waiting, probes
again every 30 s, and starts on its own once the other simulator has stopped.
"""

import asyncio
import json
import logging
import secrets
from collections.abc import Awaitable, Callable, Iterable

import aiomqtt
from sp_schemas import topics

log = logging.getLogger("mock.guard")

LISTEN_S = 8.0
REPROBE_S = 30.0

#: (topic, delivered with the retain flag, payload)
Heard = tuple[str, bool, bytes]


def live_impostor(heard: Iterable[Heard], own_nodes: set[str]) -> str | None:
    """The first of our nodes another publisher is live as, or None."""
    for topic, retained, payload in heard:
        if retained:
            continue
        node_id = topics.parse_node_id(topic)
        if node_id not in own_nodes:
            continue
        try:
            online = json.loads(payload).get("online") is True
        except (ValueError, AttributeError):
            continue
        if online:
            return node_id
    return None


async def probe(
    host: str,
    port: int,
    username: str,
    password: str,
    own_nodes: set[str],
    listen_s: float = LISTEN_S,
) -> str | None:
    """Listen on every node's health topic for listen_s: is anyone live as one of ours?"""
    heard: list[Heard] = []
    async with aiomqtt.Client(
        hostname=host,
        port=port,
        username=username or None,
        password=password or None,
        identifier=f"simulator-probe-mock-{secrets.token_hex(4)}",
    ) as client:
        await client.subscribe(topics.node_health("+"), qos=0)

        async def collect() -> None:
            async for message in client.messages:
                heard.append((str(message.topic), bool(message.retain), bytes(message.payload)))

        try:
            await asyncio.wait_for(collect(), timeout=listen_s)
        except TimeoutError:
            pass
    return live_impostor(heard, own_nodes)


async def wait_while_another_simulator_runs(
    probe_once: Callable[[], Awaitable[str | None]],
    stop: asyncio.Event,
    reprobe_s: float = REPROBE_S,
) -> bool:
    """Probe until nobody else is live as our nodes. True to start; False when
    stop was set first."""
    waited = False
    while not stop.is_set():
        try:
            impostor = await probe_once()
        except Exception as exc:  # the broker may still be starting
            log.info("guard probe failed (%s); probing again in %.0f s", exc, reprobe_s)
        else:
            if impostor is None:
                if waited:
                    log.info("no other simulator is publishing any more; starting")
                else:
                    log.info("no other simulator is publishing; starting")
                return True
            waited = True
            log.warning(
                "another simulator is publishing live as %s (the Unity simulation?); "
                "waiting, and probing again every %.0f s",
                impostor,
                reprobe_s,
            )
        try:
            await asyncio.wait_for(stop.wait(), timeout=reprobe_s)
        except TimeoutError:
            continue
    return False
