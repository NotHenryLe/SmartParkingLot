"""Review finding I4: platform/.env.example's MQTT_USERS must not drift from
nodes.yaml - the single source for "the ACL, MQTT_USERS, and the `nodes` seed"
(spec 2026-09-09 section 3.4). Only the ACL and the seed were gated before this
fix; a clean install from the template could create accounts with no ACL
block, or leave nodes with an ACL block and no account.

`python -m scripts.gen_nodes --check` is the CI gate (already run in
.github/workflows/contract.yml); this file proves it actually fails when the
template's username set differs, comparing USERNAMES ONLY. No real MQTT
password appears anywhere in this file - every value below is either a
CHANGEME_ placeholder or an obviously-fake `pw`, matching the rule that real
passwords live only in the untracked platform/.env, never in .env.example or
in source.
"""

import pytest

from scripts.gen_nodes import (
    PLATFORM,
    env_example_mqtt_usernames,
    expected_mqtt_usernames,
    load_nodes,
    main,
    render_acl,
)


def test_committed_env_example_matches_nodes_yaml():
    """The CI gate, run locally: platform/.env.example's MQTT_USERS usernames
    are exactly nodes.yaml's ids plus backend/simulator today.

    Skips where there is no mosquitto/ at all, as in the backend image, which
    ships nodes.yaml but neither the template nor the broker config. Keyed on
    that directory, which every checkout has, not on .env.example: a checkout
    that has lost its template must still fail.
    """
    mosquitto = PLATFORM / "mosquitto"
    if not mosquitto.is_dir():
        pytest.skip(f"no {mosquitto}: not a source checkout; CI runs this gate on the host")
    assert env_example_mqtt_usernames() == expected_mqtt_usernames(load_nodes())


def test_env_example_mqtt_usernames_reads_only_the_part_before_the_colon(tmp_path):
    """Proves the parser splits on the FIRST ':' and never returns a password -
    not by inspecting internals, but by checking that a value which would only
    happen to equal the expected set if passwords leaked through does not.

    Written under pytest's `tmp_path` (a fresh, auto-cleaned-up temp
    directory per test) - never under the real `platform/` directory, which
    an earlier version of this test did by mistakenly passing
    `ENV_EXAMPLE_PATH.parent` here, leaving stray `env_example_test_*.env`
    files behind in the repo on every run.
    """
    template = tmp_path / ".env.example"
    template.write_text("MQTT_USERS=alice:pw1,bob:pw2\n", encoding="utf-8")

    usernames = env_example_mqtt_usernames(template)

    assert usernames == {"alice", "bob"}
    assert "pw1" not in usernames
    assert "pw2" not in usernames


@pytest.fixture
def nodes_usernames() -> set[str]:
    return expected_mqtt_usernames(load_nodes())


@pytest.fixture
def up_to_date_acl(tmp_path, monkeypatch) -> None:
    """main() --check reads the ACL before it compares usernames. Hand it a
    freshly rendered one, so the tests below exercise the username check alone
    and do not depend on the committed mosquitto/acl, which the backend image
    does not ship (test_gen_nodes.py checks that file)."""
    acl = tmp_path / "acl"
    acl.write_text(render_acl(load_nodes()), encoding="utf-8")
    monkeypatch.setattr("scripts.gen_nodes.ACL_PATH", acl)


def _mqtt_users_line(usernames: set[str]) -> str:
    return ",".join(f"{name}:CHANGEME_mqtt_{name.replace('-', '_')}" for name in sorted(usernames))


@pytest.mark.usefixtures("up_to_date_acl")
def test_check_fails_when_the_template_is_missing_a_user(
    tmp_path, monkeypatch, nodes_usernames, capsys
):
    missing_one = nodes_usernames - {"board-1"}
    template = tmp_path / ".env.example"
    template.write_text(f"MQTT_USERS={_mqtt_users_line(missing_one)}\n", encoding="utf-8")

    monkeypatch.setattr("scripts.gen_nodes.ENV_EXAMPLE_PATH", template)
    monkeypatch.setattr("sys.argv", ["gen_nodes", "--check"])

    assert main() == 1
    err = capsys.readouterr().err
    assert "MQTT_USERS" in err
    assert "board-1" in err


@pytest.mark.usefixtures("up_to_date_acl")
def test_check_fails_when_the_template_has_an_extra_user(
    tmp_path, monkeypatch, nodes_usernames, capsys
):
    # gate-in-01 is deliberately never a real node id (it is the RETIRED id
    # the pre-fix template still listed) - a safe, obviously-wrong extra.
    plus_one = nodes_usernames | {"gate-in-01"}
    template = tmp_path / ".env.example"
    template.write_text(f"MQTT_USERS={_mqtt_users_line(plus_one)}\n", encoding="utf-8")

    monkeypatch.setattr("scripts.gen_nodes.ENV_EXAMPLE_PATH", template)
    monkeypatch.setattr("sys.argv", ["gen_nodes", "--check"])

    assert main() == 1
    err = capsys.readouterr().err
    assert "MQTT_USERS" in err
    assert "gate-in-01" in err


@pytest.mark.usefixtures("up_to_date_acl")
def test_check_passes_when_the_username_set_matches_regardless_of_order(
    tmp_path, monkeypatch, nodes_usernames, capsys
):
    """A set comparison, not a string/order comparison - the CHANGEME_
    passwords and the username order are both irrelevant to the check."""
    shuffled = sorted(nodes_usernames, reverse=True)
    template = tmp_path / ".env.example"
    template.write_text(
        "MQTT_USERS=" + ",".join(f"{name}:CHANGEME_whatever" for name in shuffled) + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr("scripts.gen_nodes.ENV_EXAMPLE_PATH", template)
    monkeypatch.setattr("sys.argv", ["gen_nodes", "--check"])

    assert main() == 0
    out = capsys.readouterr().out
    assert "MQTT_USERS usernames are up to date" in out
