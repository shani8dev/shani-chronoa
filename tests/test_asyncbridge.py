"""RED tests: do_shutdown() must stop and join the AsyncBridge thread.

Each test fails for a named defect in the current code (failing-first / RED phase).
"""

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

import pytest


class TestShutdownCleanup:
    """App shutdown must tear down the AsyncBridge worker thread."""

    def test_do_shutdown_stops_async_bridge_thread(self, stubbed_app, monkeypatch):
        # Given: a running app with a live AsyncBridge
        from shani_chronoa.asyncbridge import AsyncBridge

        stubbed_app._async = AsyncBridge()
        from types import SimpleNamespace

        released = []
        stubbed_app._agent = SimpleNamespace(
            unexport=lambda: released.append(stubbed_app._async._thread.is_alive())
        )
        try:
            assert stubbed_app._async._thread.is_alive()
            # And: the GTK chain-up is neutralized (no D-Bus unregister in tests)
            monkeypatch.setattr(Gtk.Application, "do_shutdown", lambda self: None)
            # When: the app shuts down
            stubbed_app.do_shutdown()
            # Then: the bridge thread must be stopped and joined
            assert not stubbed_app._async._thread.is_alive()
            assert released == [True]
        finally:
            # Hermetic cleanup: the assertion above already ran; this only stops
            # the daemon thread so it does not leak across the test session.
            stubbed_app._async.shutdown()

    def test_shutdown_cancels_in_flight_coroutine(self):
        # Given: a bridge with an in-flight coroutine that never completes on its own
        import asyncio
        import threading
        from shani_chronoa.asyncbridge import AsyncBridge

        bridge = AsyncBridge()
        started = threading.Event()
        cancelled = threading.Event()

        async def _never_ends():
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                raise

        bridge.run(_never_ends())
        assert started.wait(timeout=2)
        try:
            # When: the bridge shuts down
            bridge.shutdown()
            # Then: the in-flight coroutine was cancelled before shutdown returned
            assert cancelled.is_set()
            assert not bridge._thread.is_alive()
        finally:
            bridge.shutdown()

    def test_shutdown_closes_the_loop_and_rejects_new_work(self):
        from shani_chronoa.asyncbridge import AsyncBridge

        async def answer():
            return "answer"

        bridge = AsyncBridge()
        bridge.shutdown()
        assert bridge._loop.is_closed()
        request = answer()
        with pytest.raises(RuntimeError, match="shutting down"):
            bridge.run(request)
        assert request.cr_frame is None

    def test_shutdown_closes_an_open_reply_generator(self):
        import threading

        from shani_chronoa.asyncbridge import AsyncBridge

        finished = threading.Event()

        async def reply():
            try:
                yield "first chunk"
            finally:
                finished.set()

        async def read():
            stream = reply()
            assert await anext(stream) == "first chunk"
            return stream

        bridge = AsyncBridge()
        try:
            # Keep the stream alive outside the loop so garbage collection
            # cannot account for closing it.
            stream = bridge.run(read()).result(timeout=2)
            assert stream.ag_frame is not None
            bridge.shutdown()
            assert finished.is_set()
        finally:
            bridge.shutdown()

    def test_cancelled_work_and_shutdown_callbacks_do_not_reach_glib(self, monkeypatch):
        import asyncio
        import threading
        from gi.repository import GLib
        from shani_chronoa.asyncbridge import AsyncBridge

        pending = []
        scheduled = threading.Event()

        def idle_add(callback):
            pending.append(callback)
            scheduled.set()

        monkeypatch.setattr(GLib, "idle_add", idle_add)
        bridge = AsyncBridge()
        delivered = []

        async def wait():
            await asyncio.Event().wait()

        async def answer():
            return "completed"

        try:
            blocked = bridge.run(wait(), delivered.append)
            assert blocked.cancel()
            assert (
                bridge.run(answer(), delivered.append).result(timeout=2) == "completed"
            )
            assert scheduled.wait(2)
            bridge.shutdown()
            assert len(pending) == 1
            assert pending[0]() == GLib.SOURCE_REMOVE
            assert delivered == []
        finally:
            bridge.shutdown()
