"""Generate mosquitto/acl and MQTT_USERS from nodes.yaml.

Fifteen hand-maintained ACL blocks drift. One source that CI checks does not.
Mirrors the three contract gates already in .github/workflows/contract.yml.
"""

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

PLATFORM = Path(__file__).resolve().parents[2]
NODES_YAML = PLATFORM / "nodes.yaml"
ACL_PATH = PLATFORM / "mosquitto" / "acl"
ENV_EXAMPLE_PATH = PLATFORM / ".env.example"

HEADER = """# Per-device topic ACL - FR-7.2, doc 06 section 5.2.
#
# GENERATED FROM nodes.yaml - DO NOT EDIT BY HAND.
#     python -m scripts.gen_nodes            # write
#     python -m scripts.gen_nodes --check    # CI
#
# There is deliberately no wildcard allow below the backend: the requirement is
# that a gate node's credentials cannot publish to a slot topic, and a rule like
# "topic write spl/v1/#" would make that claim false while looking tidy.

# --- the platform itself ---------------------------------------------------
user backend
topic readwrite spl/v1/#
"""


@dataclass
class NodeSpec:
    id: str
    kind: str
    label: str = ""
    zones: list[int] = field(default_factory=list)


def load_nodes(path: Path = NODES_YAML) -> list[NodeSpec]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [NodeSpec(**entry) for entry in data["nodes"]]


def _rules(node: NodeSpec) -> list[str]:
    if node.kind == "gate":
        return [
            f"topic write spl/v1/gate/{node.id}/event",
            f"topic write spl/v1/gate/{node.id}/card",
            f"topic write spl/v1/gate/{node.id}/status",
            f"topic write spl/v1/node/{node.id}/health",
            f"topic read spl/v1/gate/{node.id}/cmd",
            f"topic read spl/v1/node/{node.id}/cmd",
        ]
    if node.kind == "zone":
        rules = [f"topic write spl/v1/zone/{z}/slots" for z in node.zones]
        rules.append(f"topic write spl/v1/node/{node.id}/health")
        rules += [f"topic read spl/v1/zone/{z}/config" for z in node.zones]
        rules.append(f"topic read spl/v1/node/{node.id}/cmd")
        return rules
    if node.kind == "sonar":
        return [
            f"topic write spl/v1/sensor/{node.id}/readings",
            f"topic write spl/v1/node/{node.id}/health",
            f"topic read spl/v1/node/{node.id}/cmd",
        ]
    if node.kind == "board":
        return [
            f"topic read spl/v1/board/{node.id}/display",
            "topic read spl/v1/slot/+/state",
        ]
    raise ValueError(f"unknown node kind {node.kind!r} for {node.id}")


def render_acl(nodes: list[NodeSpec]) -> str:
    out = [HEADER]
    for node in nodes:
        out.append(
            f"\n# --- {node.label or node.id} " + "-" * max(0, 60 - len(node.label or node.id))
        )
        out.append(f"user {node.id}")
        out.extend(_rules(node))

    out.append("\n# --- simulator (mock publisher and the Unity SimBridge) --------------------")
    out.append("# Everything it publishes carries sim=true, which every evaluation query")
    out.append("# filters out (FR-10, Phase 6 DoD). It reads every node's health for the")
    out.append("# guard that keeps the mock and Unity from running at once (plan 3).")
    out.append("user simulator")
    for node in nodes:
        out.extend(rule for rule in _rules(node) if rule.startswith("topic write"))
    out.extend([
        "topic read spl/v1/gate/+/cmd",
        "topic read spl/v1/zone/+/config",
        "topic read spl/v1/node/+/cmd",
        "topic read spl/v1/node/+/health",
        "topic read spl/v1/slot/+/state",
    ])
    return "\n".join(out) + "\n"


def render_mqtt_users(nodes: list[NodeSpec]) -> str:
    """The MQTT_USERS names for platform/.env. Passwords are never generated here."""
    return ",".join(["backend", "simulator", *(n.id for n in nodes)])


def expected_mqtt_usernames(nodes: list[NodeSpec]) -> set[str]:
    """The exact username set MQTT_USERS must have: every node id, plus the
    two accounts render_mqtt_users() always leads with."""
    return {"backend", "simulator", *(n.id for n in nodes)}


def env_example_mqtt_usernames(path: Path | None = None) -> set[str]:
    """The usernames platform/.env.example's MQTT_USERS line currently lists.

    Reads only usernames (the part before each ``:``) - passwords are never
    parsed, compared, or logged, so a real one pasted in by mistake would
    still not leak through this function's return value.

    ``path`` defaults to the CURRENT value of the module-level
    ``ENV_EXAMPLE_PATH`` at CALL time, not at import time: a plain
    ``path: Path = ENV_EXAMPLE_PATH`` default is bound once, when this
    function is defined, so a test that monkeypatches
    ``scripts.gen_nodes.ENV_EXAMPLE_PATH`` would silently keep reading the
    real committed file through this default instead of the patched one.
    """
    if path is None:
        path = ENV_EXAMPLE_PATH
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("MQTT_USERS="):
            value = line[len("MQTT_USERS="):]
            return {pair.split(":", 1)[0] for pair in value.split(",") if pair}
    raise ValueError(f"{path}: no MQTT_USERS= line found")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true",
        help="exit 1 if the committed ACL or .env.example's MQTT_USERS usernames differ",
    )
    args = parser.parse_args()

    nodes = load_nodes()
    rendered = render_acl(nodes)
    if args.check:
        ok = True
        if ACL_PATH.read_text(encoding="utf-8") != rendered:
            print("error: mosquitto/acl is out of date.", file=sys.stderr)
            print("Run: python -m scripts.gen_nodes", file=sys.stderr)
            ok = False

        # Single-source rule (spec 3.4): .env.example's MQTT_USERS usernames
        # must be exactly nodes.yaml's ids plus backend/simulator - a clean
        # install from the template must not create an account with no ACL
        # block, or leave a node with an ACL block and no account. Usernames
        # only: the CHANGEME_ passwords in the template are never generated
        # and are deliberately not compared here.
        expected = expected_mqtt_usernames(nodes)
        actual = env_example_mqtt_usernames()
        if actual != expected:
            missing = sorted(expected - actual)
            extra = sorted(actual - expected)
            print(
                f"error: {ENV_EXAMPLE_PATH} MQTT_USERS usernames are out of date.",
                file=sys.stderr,
            )
            if missing:
                print(f"  missing: {', '.join(missing)}", file=sys.stderr)
            if extra:
                print(f"  extra: {', '.join(extra)}", file=sys.stderr)
            print(
                "Update MQTT_USERS to list exactly nodes.yaml's ids plus backend/simulator "
                "(keep each CHANGEME_ password - never paste in a real one).",
                file=sys.stderr,
            )
            ok = False

        if not ok:
            return 1
        print("mosquitto/acl is up to date")
        print(f"{ENV_EXAMPLE_PATH.name} MQTT_USERS usernames are up to date")
        return 0

    ACL_PATH.write_text(rendered, encoding="utf-8")
    print(f"wrote {ACL_PATH}")
    print(f"MQTT_USERS names: {render_mqtt_users(nodes)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
