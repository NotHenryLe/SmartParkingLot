"""The Redis clients' timeouts - spec 2026-09-26 section 4.4. Making a client
connects nothing, so no Redis is needed."""

from app.core import bus


def test_commands_give_up_after_two_seconds(monkeypatch):
    monkeypatch.setattr(bus, "_client", None)
    options = bus.get_redis().connection_pool.connection_kwargs
    assert (options["socket_connect_timeout"], options["socket_timeout"]) == (2.0, 2.0)


def test_a_subscription_waits_for_its_next_message_however_long_it_takes(monkeypatch):
    monkeypatch.setattr(bus, "_subscriber", None)
    options = bus.get_subscriber().connection_pool.connection_kwargs
    assert options["socket_connect_timeout"] == 2.0
    assert options.get("socket_timeout") is None


async def test_closing_closes_both_clients(monkeypatch):
    closed: list[str] = []

    class Client:
        def __init__(self, name: str) -> None:
            self.name = name

        async def aclose(self) -> None:
            closed.append(self.name)

    monkeypatch.setattr(bus, "_client", Client("commands"))
    monkeypatch.setattr(bus, "_subscriber", Client("subscriptions"))
    await bus.close_redis()
    assert sorted(closed) == ["commands", "subscriptions"]
    assert (bus._client, bus._subscriber) == (None, None)
