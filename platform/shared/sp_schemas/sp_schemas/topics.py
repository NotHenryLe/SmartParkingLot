"""The MQTT topic tree - doc 06 section 5.

Topics are built here and nowhere else. A typo in a topic string is otherwise
a silent failure: the publish succeeds, nobody is subscribed, and the event is
gone. Building them from functions makes that a NameError instead.
"""

PREFIX = "spl/v1"

# --- edge -> server --------------------------------------------------------
GATE_EVENT = PREFIX + "/gate/{gate_id}/event"
GATE_CARD = PREFIX + "/gate/{gate_id}/card"
GATE_STATUS = PREFIX + "/gate/{gate_id}/status"
ZONE_SLOTS = PREFIX + "/zone/{zone_id}/slots"
SENSOR_READINGS = PREFIX + "/sensor/{node_id}/readings"
NODE_HEALTH = PREFIX + "/node/{node_id}/health"

# --- server -> edge / all --------------------------------------------------
GATE_CMD = PREFIX + "/gate/{gate_id}/cmd"
SLOT_STATE = PREFIX + "/slot/{slot_code}/state"
BOARD_DISPLAY = PREFIX + "/board/{board_id}/display"
ZONE_CONFIG = PREFIX + "/zone/{zone_id}/config"
NODE_CMD = PREFIX + "/node/{node_id}/cmd"

#: Everything the ingestor subscribes to, each with the QoS it asks for.
#: Server-published topics are excluded so the backend never re-ingests its own
#: output.
#:
#: While the backend is away the broker keeps the QoS 1 messages for it and drops
#: the QoS 0 ones (NFR-5). What happened in the lot is kept: a bay's state, a
#: vehicle at a gate. A card tap is a question asked now: the driver taps again,
#: and a barrier that opens minutes later opens for somebody else. A gate's status
#: and a node's health are retained, so the latest is replayed on subscribing, and
#: a queue of old heartbeats would only crowd out the events.
INGEST_SUBSCRIPTIONS: dict[str, int] = {
    PREFIX + "/gate/+/event": 1,
    PREFIX + "/gate/+/card": 0,
    PREFIX + "/gate/+/status": 0,
    PREFIX + "/zone/+/slots": 1,
    PREFIX + "/sensor/+/readings": 1,
    PREFIX + "/node/+/health": 0,
}


def gate_event(gate_id: str) -> str:
    return GATE_EVENT.format(gate_id=gate_id)


def gate_card(gate_id: str) -> str:
    return GATE_CARD.format(gate_id=gate_id)


def gate_cmd(gate_id: str) -> str:
    return GATE_CMD.format(gate_id=gate_id)


def gate_status(gate_id: str) -> str:
    return GATE_STATUS.format(gate_id=gate_id)


def zone_slots(zone_id: str | int) -> str:
    return ZONE_SLOTS.format(zone_id=zone_id)


def zone_config(zone_id: str | int) -> str:
    return ZONE_CONFIG.format(zone_id=zone_id)


def sensor_readings(node_id: str) -> str:
    return SENSOR_READINGS.format(node_id=node_id)


def node_health(node_id: str) -> str:
    return NODE_HEALTH.format(node_id=node_id)


def node_cmd(node_id: str) -> str:
    return NODE_CMD.format(node_id=node_id)


def slot_state(slot_code: str) -> str:
    return SLOT_STATE.format(slot_code=slot_code)


def board_display(board_id: str) -> str:
    return BOARD_DISPLAY.format(board_id=board_id)


def parse_node_id(topic: str) -> str | None:
    """Extract the device id from any topic in the tree.

    Needed for the LWT case, where the payload is {"online": false} and the only
    statement of *which* node died is the topic itself.
    """
    parts = topic.split("/")
    if len(parts) < 4 or parts[0] != "spl" or parts[1] != "v1":
        return None
    return parts[3]
