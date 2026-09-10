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
        out.append(f"\n# --- {node.label or node.id} " + "-" * max(0, 60 - len(node.label or node.id)))
        out.append(f"user {node.id}")
        out.extend(_rules(node))

    out.append("\n# --- simulator (mock publisher and the Unity SimBridge) --------------------")
    out.append("# Everything it publishes carries sim=true, which every evaluation query")
    out.append("# filters out (FR-10, Phase 6 DoD).")
    out.append("user simulator")
    for node in nodes:
        out.extend(rule for rule in _rules(node) if rule.startswith("topic write"))
    out.extend([
        "topic read spl/v1/gate/+/cmd",
        "topic read spl/v1/zone/+/config",
        "topic read spl/v1/node/+/cmd",
        "topic read spl/v1/slot/+/state",
    ])
    return "\n".join(out) + "\n"


def render_mqtt_users(nodes: list[NodeSpec]) -> str:
    """The MQTT_USERS names for platform/.env. Passwords are never generated here."""
    return ",".join(["backend", "simulator", *(n.id for n in nodes)])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="exit 1 if the committed ACL differs")
    args = parser.parse_args()

    rendered = render_acl(load_nodes())
    if args.check:
        if ACL_PATH.read_text(encoding="utf-8") != rendered:
            print("error: mosquitto/acl is out of date.", file=sys.stderr)
            print("Run: python -m scripts.gen_nodes", file=sys.stderr)
            return 1
        print("mosquitto/acl is up to date")
        return 0

    ACL_PATH.write_text(rendered, encoding="utf-8")
    print(f"wrote {ACL_PATH}")
    print(f"MQTT_USERS names: {render_mqtt_users(load_nodes())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
