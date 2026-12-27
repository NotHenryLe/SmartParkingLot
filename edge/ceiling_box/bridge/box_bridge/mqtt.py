"""The bridge on the broker, as two nodes: the broker's ACL is per node, so the
sonar and the zone camera each have their own login, connection and last will.

The pipeline publishes while holding its lock, so publishing only queues. The
other direction is paho's network thread: `on_connect` calls back into the
pipeline, which is safe because paho holds none of the locks `publish` takes
while it runs that callback. `on_disconnect` can run with paho's message lock
held, so it takes no lock at all."""

import logging
import threading
import time
from collections.abc import Callable

from paho.mqtt import client as paho
from sp_schemas import topics
from sp_schemas.mqtt import NodeHealth, SensorReadings, ZoneSlots

from .config import BridgeConfig, Secrets

log = logging.getLogger(__name__)

#: The last will, and what a node says when the bridge stops.
OFFLINE = '{"online":false}'
#: The longest wait before another try at the broker.
RECONNECT_MAX_S = 30
#: How long stop() waits for the offline messages, and then for the threads.
STOP_WAIT_S = 2.0
STOP_JOIN_S = 1.0


class _Node:
    """One node's connection and what has been said about it."""

    def __init__(self, node_id: str, client: paho.Client) -> None:
        self.node_id = node_id
        self.client = client
        self.connected = False
        #: A refusal and an unreachable broker are each logged once, not at
        #: every retry.
        self.refusal_said = False
        self.unreachable_said = False


class MqttPublisher:
    """The pipeline's Publisher. A message for a node that is not connected is
    dropped: on reconnecting `on_reconnect` asks for the current state instead."""

    def __init__(
        self,
        config: BridgeConfig,
        secrets: Secrets,
        on_reconnect: Callable[[str], None],
        client_factory: Callable[..., paho.Client] = paho.Client,
    ) -> None:
        self._config = config
        self._on_reconnect = on_reconnect
        #: Makes stop() and a publish exclude each other.
        self._lock = threading.Lock()
        self._stopping = False
        self._nodes: dict[str, _Node] = {}
        for node_id, password in (
            (config.sonar_node_id, secrets.mqtt_password_sonar),
            (config.zone_node_id, secrets.mqtt_password_zone),
        ):
            client = client_factory(
                paho.CallbackAPIVersion.VERSION2, client_id=f"box-bridge-{node_id}"
            )
            node = self._nodes[node_id] = _Node(node_id, client)
            client.username_pw_set(node_id, password)
            client.will_set(topics.node_health(node_id), OFFLINE, qos=1, retain=True)
            client.reconnect_delay_set(1, RECONNECT_MAX_S)
            client.on_connect = self._connect_callback(node)
            client.on_disconnect = self._disconnect_callback(node)
            client.on_connect_fail = self._connect_fail_callback(node)

    def start(self) -> None:
        """Connect in the background, and keep trying."""
        for node in self._nodes.values():
            node.client.connect_async(self._config.mqtt_host, self._config.mqtt_port)
            node.client.loop_start()

    def stop(self) -> None:
        """Say offline for both nodes and disconnect; a clean disconnect makes the
        broker drop the last will. Nothing is published afterwards."""
        sent: list[tuple[str, paho.MQTTMessageInfo]] = []
        with self._lock:
            self._stopping = True
            for node in self._nodes.values():
                if not node.connected:
                    continue
                topic = topics.node_health(node.node_id)
                try:
                    info = node.client.publish(topic, OFFLINE, qos=1, retain=True)
                except Exception:  # the other node still has to be told
                    log.exception("MQTT %s: could not say offline", node.node_id)
                else:
                    sent.append((node.node_id, info))
        deadline = time.monotonic() + STOP_WAIT_S
        for node_id, info in sent:
            try:
                info.wait_for_publish(max(0.0, deadline - time.monotonic()))
                confirmed = info.is_published()
            except (RuntimeError, ValueError):  # the connection went
                confirmed = False
            if not confirmed:
                log.warning("MQTT %s: the offline message was not confirmed", node_id)
        for node in self._nodes.values():
            try:
                node.client.disconnect()
            except Exception:
                log.exception("MQTT %s: could not disconnect", node.node_id)
        # loop_stop joins paho's thread without a limit, and that thread may be in
        # the middle of trying a broker that does not answer. It is a daemon.
        stoppers = [
            threading.Thread(target=node.client.loop_stop, daemon=True)
            for node in self._nodes.values()
        ]
        for stopper in stoppers:
            stopper.start()
        deadline = time.monotonic() + STOP_JOIN_S
        for stopper in stoppers:
            stopper.join(max(0.0, deadline - time.monotonic()))

    # --- the pipeline's Publisher --------------------------------------------

    def health(self, node_id: str, message: NodeHealth) -> None:
        topic = topics.node_health(node_id)
        self._publish(node_id, topic, message, qos=1, retain=True)

    def readings(self, message: SensorReadings) -> None:
        topic = topics.sensor_readings(message.node_id)
        self._publish(message.node_id, topic, message, qos=0, retain=False)

    def slots(self, message: ZoneSlots) -> None:
        topic = topics.zone_slots(self._config.zone_id)
        self._publish(message.node_id, topic, message, qos=1, retain=False)

    def _publish(self, node_id: str, topic: str, message, *, qos: int, retain: bool) -> None:
        try:
            with self._lock:
                node = self._nodes[node_id]
                if node.connected and not self._stopping:
                    node.client.publish(topic, message.model_dump_json(), qos=qos, retain=retain)
        except Exception:
            log.exception("could not publish to %s", topic)

    # --- paho's thread --------------------------------------------------------

    def _connect_callback(self, node: _Node) -> Callable:
        def on_connect(client, userdata, flags, reason_code, properties) -> None:
            if self._stopping:
                return
            if reason_code.is_failure:
                if not node.refusal_said:
                    node.refusal_said = True
                    log.error(
                        "MQTT %s: the broker refused the login (%s); check this node's "
                        "password in .env and on the broker",
                        node.node_id,
                        reason_code,
                    )
                return
            try:
                # paho would send again what the last connection did not confirm,
                # after the fresh state: an old online=true could end up retained.
                client.drop_out_messages()
                node.connected = True
                node.refusal_said = node.unreachable_said = False
                log.info("MQTT %s: connected", node.node_id)
                self._on_reconnect(node.node_id)
            except Exception:  # would end paho's thread
                log.exception("MQTT %s: could not send the state again", node.node_id)

        return on_connect

    def _disconnect_callback(self, node: _Node) -> Callable:
        def on_disconnect(client, userdata, flags, reason_code, properties) -> None:
            was_connected, node.connected = node.connected, False
            if was_connected and not self._stopping:
                node.unreachable_said = True  # the tries that follow add nothing
                log.warning(
                    "MQTT %s: connection to the broker lost (%s)", node.node_id, reason_code
                )

        return on_disconnect

    def _connect_fail_callback(self, node: _Node) -> Callable:
        def on_connect_fail(client, userdata) -> None:
            if not node.unreachable_said:
                node.unreachable_said = True
                log.warning(
                    "MQTT %s: cannot reach the broker at %s:%d, still trying",
                    node.node_id,
                    self._config.mqtt_host,
                    self._config.mqtt_port,
                )

        return on_connect_fail
