"""Whether libatspi can be used in this process without killing it.

libatspi does not fail when it cannot reach the accessibility bus: it calls
g_error ("AT-SPI: Couldn't connect to accessibility bus") and the process
aborts - the assistant, not just the call. No try/except catches it. Measured
more than once: a CI runner with no session bus (2026-11-10, 2026-12-24), and a
test suite whose private bus had gone away while libatspi still held the old
address (2026-12-28, `windows/atspi.py` listing windows for `open_application`).

So every in-process use of libatspi asks this first, with calls that fail as
exceptions:

- the session bus address worked out from the environment *now* - not
  `Gio.bus_get_sync`, which hands back a connection cached from an earlier
  environment, passes, and then libatspi aborts anyway;
- `org.a11y.Bus.GetAddress` on a fresh connection to it;
- a connection to the address it gives, which is the step that aborts.

The address that worked is exported as `AT_SPI_BUS_ADDRESS`, which libatspi
reads before anything else; without it, libatspi asks its own cached session
connection, which can be one whose bus is gone.

One implementation for the whole package: there were three copies (the
accessibility sense, the window backend, the UI driver) with different gaps,
and a fourth caller with none.
"""

from __future__ import annotations

import os


class Unavailable(Exception):
    """No accessibility bus this process can use - the sentence says why."""


def ensure(timeout_seconds: float = 2.0) -> None:
    """Return when libatspi can be used safely; raise `Unavailable` otherwise."""
    try:
        from gi.repository import Gio, GLib
    except ImportError as exc:  # pragma: no cover - gi is a hard dependency
        raise Unavailable(f"GLib is not available ({exc})") from exc

    timeout_ms = int(timeout_seconds * 1000)
    client = (Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
              | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION)

    def connects(address: str) -> bool:
        try:
            Gio.DBusConnection.new_for_address_sync(address, client, None, None).close_sync(None)
            return True
        except Exception:  # noqa: BLE001
            return False

    def discovered() -> str:
        session = Gio.DBusConnection.new_for_address_sync(
            Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None), client, None, None)
        try:
            reply = session.call_sync(
                "org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress",
                None, GLib.VariantType.new("(s)"), Gio.DBusCallFlags.NONE, timeout_ms, None)
        finally:
            session.close_sync(None)
        return reply.unpack()[0]

    exported = os.environ.get("AT_SPI_BUS_ADDRESS", "")
    if exported and connects(exported):
        return
    try:
        address = discovered()
    except Exception as exc:  # noqa: BLE001 - every failure means "no bus"
        raise Unavailable(
            f"there is no accessibility bus to ask ({exc}); is at-spi-bus-launcher running?"
        ) from exc
    if not address or not connects(address):
        raise Unavailable("the accessibility bus did not accept a connection")
    os.environ["AT_SPI_BUS_ADDRESS"] = address


def reachable(timeout_seconds: float = 2.0) -> bool:
    """`ensure()` as a yes or no."""
    try:
        ensure(timeout_seconds)
        return True
    except Unavailable:
        return False
