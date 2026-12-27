"""The publisher: two nodes, each on its own connection, and never a blocked pipeline."""

import json
import logging
from datetime import UTC, datetime

import pytest
from fakes import one_box
from paho.mqtt.client import CallbackAPIVersion
from sp_schemas.enums import SlotState, Source
from sp_schemas.ids import uuid7
from sp_schemas.mqtt import (
    NodeHealth,
    SensorReading,
    SensorReadings,
    SlotObservation,
    ZoneSlots,
)

from box_bridge.mqtt import MqttPublisher

SONAR, ZONE = "sonar-c1", "zone-c-1"
NOW = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)
ACCEPTED, REFUSED = False, True


class FakeReason:
    def __init__(self, is_failure):
        self.is_failure = is_failure

    def __str__(self):
        return "Not authorized" if self.is_failure else "Success"


class FakeInfo:
    def __init__(self, client):
        self.client = client

    def wait_for_publish(self, timeout=None):
        self.client.calls.append(("wait", timeout))

    def is_published(self):
        return self.client.confirms


class FakeClient:
    """What MqttPublisher uses of paho.Client, writing down every call."""

    def __init__(self, callback_api_version, client_id=""):
        self.api, self.client_id = callback_api_version, client_id
        self.calls = []
        self.published = []
        self.login = self.will = self.address = None
        self.confirms = True

    def username_pw_set(self, username, password=None):
        self.login = (username, password)

    def will_set(self, topic, payload=None, qos=0, retain=False):
        self.will = (topic, json.loads(payload), qos, retain)

    def reconnect_delay_set(self, min_delay, max_delay):
        pass

    def connect_async(self, host, port):
        self.address = (host, port)

    def loop_start(self):
        self.calls.append("loop_start")

    def loop_stop(self):
        self.calls.append("loop_stop")

    def disconnect(self):
        self.calls.append("disconnect")

    def drop_out_messages(self):
        self.calls.append("drop")

    def publish(self, topic, payload=None, qos=0, retain=False):
        self.published.append((topic, json.loads(payload), qos, retain))
        self.calls.append("publish")
        return FakeInfo(self)

    # --- what paho's thread would do ---

    def connack(self, refused=ACCEPTED):
        self.on_connect(self, None, None, FakeReason(refused), None)

    def lose(self):
        self.on_disconnect(self, None, None, FakeReason(True), None)


@pytest.fixture
def config(tmp_path):
    return one_box(tmp_path, mqtt_port=1999)


PASSWORDS = {SONAR: "sonar-secret", ZONE: "zone-secret"}


class Broker:
    """A started publisher and its clients."""

    def __init__(self, config, passwords=PASSWORDS):
        self.clients = {}
        self.reconnects = []
        self.publisher = MqttPublisher(config, passwords, self.reconnects.append, self.make)
        self.publisher.start()

    def make(self, *args, **kwargs):
        client = FakeClient(*args, **kwargs)
        self.clients[client.client_id.removeprefix("box-bridge-")] = client
        return client

    def connect(self):
        for client in self.clients.values():
            client.connack()


@pytest.fixture
def broker(config):
    return Broker(config)


def envelope(node_id):
    return {"event_id": uuid7(), "node_id": node_id, "ts": NOW, "sim": False}


def readings():
    reading = SensorReading(
        slot_id="C1-1", sensor_index=0, distance_mm=1150, raw_state=SlotState.OCCUPIED
    )
    return SensorReadings(**envelope(SONAR), readings=[reading])


def slots():
    slot = SlotObservation(slot_id="C1-1", state=SlotState.FREE, fill_ratio=0.1)
    return ZoneSlots(**envelope(ZONE), source=Source.CAMERA, slots=[slot])


def test_each_node_has_its_own_client_login_and_last_will(broker):
    assert set(broker.clients) == {SONAR, ZONE}
    for node_id, password in ((SONAR, "sonar-secret"), (ZONE, "zone-secret")):
        client = broker.clients[node_id]
        assert client.api is CallbackAPIVersion.VERSION2
        assert client.login == (node_id, password)
        assert client.will == (f"spl/v1/node/{node_id}/health", {"online": False}, 1, True)
        assert client.address == ("127.0.0.1", 1999)
        assert client.calls == ["loop_start"]


def test_messages_go_to_their_topics_through_their_clients(broker):
    broker.connect()
    broker.publisher.readings(readings())
    broker.publisher.slots(6, slots())
    broker.publisher.health(SONAR, NodeHealth(node_id=SONAR, online=True))
    sonar, zone = broker.clients[SONAR], broker.clients[ZONE]
    (reading_topic, reading, reading_qos, reading_retain), health = sonar.published
    assert (reading_topic, reading_qos, reading_retain) == (
        "spl/v1/sensor/sonar-c1/readings",
        1,  # a lost one would leave the bay wrong for up to a minute
        False,
    )
    assert SensorReadings.model_validate(reading).readings[0].distance_mm == 1150
    assert (health[0], health[2], health[3]) == ("spl/v1/node/sonar-c1/health", 1, True)
    assert health[1]["online"] is True
    ((slot_topic, slot, slot_qos, slot_retain),) = zone.published
    assert (slot_topic, slot_qos, slot_retain) == ("spl/v1/zone/6/slots", 1, False)
    assert ZoneSlots.model_validate(slot).node_id == ZONE


def test_a_shared_login_sends_each_state_to_its_own_zone(broker):
    broker.connect()
    broker.publisher.slots(6, slots())
    broker.publisher.slots(7, slots())
    topics = [topic for topic, *_ in broker.clients[ZONE].published]
    assert topics == ["spl/v1/zone/6/slots", "spl/v1/zone/7/slots"]


def test_a_zone_node_that_sends_for_itself_keeps_its_login(tmp_path):
    """A second client under that login would throw the first off the broker."""
    config = one_box(tmp_path, zone={"camera_from": "zone_node"})
    assert set(Broker(config, {SONAR: "sonar-secret"}).clients) == {SONAR}


def test_nothing_is_published_while_not_connected(broker):
    def publish_all():
        broker.publisher.readings(readings())
        broker.publisher.slots(6, slots())
        broker.publisher.health(SONAR, NodeHealth(online=False))

    publish_all()
    assert broker.clients[SONAR].published == broker.clients[ZONE].published == []
    broker.connect()
    broker.clients[SONAR].lose()
    publish_all()
    assert broker.clients[SONAR].published == []
    assert len(broker.clients[ZONE].published) == 1  # the other node is still up


def test_every_connect_drops_stale_messages_then_asks_for_the_state_again(broker):
    sonar = broker.clients[SONAR]
    sonar.connack()
    sonar.lose()
    sonar.connack()
    assert broker.reconnects == [SONAR, SONAR]
    assert sonar.calls.count("drop") == 2


def test_the_state_can_be_published_from_within_the_reconnect(broker):
    broker.publisher._on_reconnect = lambda node_id: broker.publisher.health(
        node_id, NodeHealth(online=True)
    )
    broker.clients[SONAR].connack()
    assert len(broker.clients[SONAR].published) == 1
    assert broker.clients[SONAR].calls.index("drop") < broker.clients[SONAR].calls.index("publish")


def test_a_refused_login_is_said_once_and_asks_for_nothing(broker, caplog):
    caplog.set_level(logging.INFO, logger="box_bridge.mqtt")
    sonar = broker.clients[SONAR]
    for _ in range(3):
        sonar.connack(REFUSED)
        sonar.lose()
    assert broker.reconnects == []
    (record,) = caplog.records
    assert "refused" in record.message and SONAR in record.message
    assert "sonar-secret" not in caplog.text


def test_an_unreachable_broker_is_said_once_until_it_is_back(broker, caplog):
    caplog.set_level(logging.INFO, logger="box_bridge.mqtt")
    sonar = broker.clients[SONAR]
    for _ in range(3):
        sonar.on_connect_fail(sonar, None)
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    sonar.connack()
    sonar.lose()
    sonar.on_connect_fail(sonar, None)
    assert [r.levelname for r in caplog.records] == ["WARNING", "INFO", "WARNING"]


def test_neither_a_publish_nor_a_reconnect_that_raises_escapes(broker, caplog):
    def fail(*args, **kwargs):
        raise OSError("gone")

    broker.publisher._on_reconnect = fail
    broker.connect()
    broker.clients[SONAR].publish = fail
    broker.publisher.health(SONAR, NodeHealth(online=True))
    assert caplog.text.count("Traceback") == 3


def test_stop_says_offline_for_both_waits_then_disconnects(broker):
    broker.connect()
    broker.publisher.stop()
    for node_id, client in broker.clients.items():
        topic = f"spl/v1/node/{node_id}/health"
        assert client.published[-1] == (topic, {"online": False}, 1, True)
        kinds = [call if isinstance(call, str) else call[0] for call in client.calls[-4:]]
        assert kinds == ["publish", "wait", "disconnect", "loop_stop"]
        ((_, timeout),) = [call for call in client.calls if isinstance(call, tuple)]
        assert 0 <= timeout <= 2


def test_nothing_is_published_after_stop_even_if_the_broker_comes_back(broker):
    broker.connect()
    broker.publisher.stop()
    sent = {node_id: list(client.published) for node_id, client in broker.clients.items()}
    broker.connect()
    broker.publisher.health(SONAR, NodeHealth(online=True))
    broker.publisher.readings(readings())
    broker.publisher.slots(6, slots())
    assert {node_id: client.published for node_id, client in broker.clients.items()} == sent
    assert broker.reconnects == [SONAR, ZONE]


def test_stop_without_a_broker_publishes_nothing_and_still_ends(broker):
    broker.publisher.stop()
    for client in broker.clients.values():
        assert client.published == []
        assert client.calls == ["loop_start", "disconnect", "loop_stop"]


def test_a_publish_that_raises_at_stop_does_not_cost_the_other_node(broker, caplog):
    broker.connect()

    def fail(*args, **kwargs):
        raise OSError("gone")

    broker.clients[SONAR].publish = fail
    broker.publisher.stop()
    topic = f"spl/v1/node/{ZONE}/health"
    assert broker.clients[ZONE].published == [(topic, {"online": False}, 1, True)]
    for client in broker.clients.values():
        assert client.calls[-2:] == ["disconnect", "loop_stop"]
    assert SONAR in caplog.text


def test_an_offline_message_that_is_not_confirmed_is_logged(broker, caplog):
    broker.connect()
    broker.clients[ZONE].confirms = False
    broker.publisher.stop()
    (record,) = [r for r in caplog.records if r.levelname == "WARNING"]
    assert ZONE in record.message and "not confirmed" in record.message
