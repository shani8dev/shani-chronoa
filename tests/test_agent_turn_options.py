"""The Agent's additive turn options and cancellation.

TurnWith answers three gaps the shell's panel and a terminal client both hit:
attaching a file, continuing/starting a conversation, and a one-shot answer
that leaves no transcript. Cancel stops a turn that is still running. Plain
Turn is left alone; these are additive methods, not a rewrite of it.

The XML is part of the test because the shell copies it: a method present in
`AgentService` but absent from the introspection XML fails as UnknownMethod on
the wire, which a module-level unit test would never see.
"""

import asyncio
import json
import threading
import time

from gi.repository import GLib

from shani_chronoa import agent_service, conversation_store
from shani_chronoa.agent_contract import XML
from shani_chronoa.asyncbridge import AsyncBridge


class _Params:
    def __init__(self, values):
        self._values = values

    def unpack(self):
        return self._values


class _Invocation:
    def __init__(self):
        self.value = None
        self.error = None

    def return_value(self, variant):
        self.value = variant.unpack() if variant is not None else None

    def return_dbus_error(self, name, message):
        self.error = (name, message)


class _Coro:
    def close(self):
        pass


class _Async:
    def __init__(self):
        self.calls = []

    def run(self, coro, callback):
        self.calls.append((coro, callback))
        getattr(coro, "close", lambda: None)()


class _Assistant:
    def __init__(self):
        self.calls = []
        self.switched = []

    def handle(self, text, sink=None):
        self.calls.append((text, sink))
        return _Coro()

    def switch_session(self, path):
        self.switched.append(path)
        return 0


class _App:
    def __init__(self):
        self.assistant = _Assistant()
        self._async = _Async()
        self.llm = object()
        self.llm_patch_targets = None


def _service(app=None):
    return agent_service.AgentService(app or _App())


def _call(service, method, *args):
    invocation = _Invocation()
    getattr(service, method)(None, None, None, None, method, _Params(args), invocation)
    return invocation


def test_contract_xml_has_the_two_new_methods():
    from xml.etree import ElementTree

    node = ElementTree.fromstring(XML.replace("{IFACE}", "dev.shani.chronoa.Agent"))
    methods = {
        m.get("name"): [
            (a.get("name"), a.get("type"), a.get("direction")) for a in m.iter("arg")
        ]
        for m in node.iter("method")
    }
    assert methods["Turn"] == [("text", "s", "in"), ("turn_id", "s", "out")]
    assert methods["TurnWith"] == [
        ("text", "s", "in"),
        ("options_json", "s", "in"),
        ("turn_id", "s", "out"),
    ]
    assert methods["Cancel"] == [("turn_id", "s", "in"), ("ok", "b", "out")]
    assert "Event" in {s.get("name") for s in node.iter("signal")}


def test_turnwith_rejects_bad_options_without_starting_a_turn():
    app = _App()
    service = _service(app)
    assert (
        _call(service, "TurnWith", "hello", "not json").error[0].endswith("InvalidArgs")
    )
    assert _call(service, "TurnWith", "hello", "[]").error[0].endswith("InvalidArgs")
    assert (
        _call(service, "TurnWith", "hello", '{"paths": "x"}')
        .error[0]
        .endswith("InvalidArgs")
    )
    assert _call(service, "TurnWith", "   ", "{}").error[0].endswith("InvalidArgs")
    assert app.assistant.calls == []


def test_turnwith_attaches_files_using_the_engine_block(tmp_path, monkeypatch):
    note = tmp_path / "note.txt"
    note.write_text("hello", encoding="utf-8")
    app = _App()
    service = _service(app)
    inv = _call(service, "TurnWith", "read my note", json.dumps({"paths": [str(note)]}))
    assert inv.error is None, inv.error
    text, _sink = app.assistant.calls[0]
    assert text.startswith("read my note")
    assert "[Attached files" in text
    assert str(note) in text


def test_turnwith_can_start_a_fresh_conversation(tmp_path, monkeypatch):
    monkeypatch.setattr(conversation_store, "session_dir", lambda: tmp_path)
    app = _App()
    service = _service(app)
    inv = _call(service, "TurnWith", "hello", json.dumps({"conversation": "new"}))
    assert inv.error is None, inv.error
    assert len(app.assistant.switched) == 1
    assert app.assistant.switched[0].parent == tmp_path
    assert (
        app.assistant.switched[0].exists() is False
    )  # the session file, not the index


def test_turnwith_can_resume_a_saved_conversation(tmp_path, monkeypatch):
    monkeypatch.setattr(conversation_store, "session_dir", lambda: tmp_path)
    sid = conversation_store.new_session(tmp_path)
    conversation_store.rename(tmp_path, sid, "Holiday plans")
    app = _App()
    service = _service(app)
    inv = _call(
        service, "TurnWith", "continue", json.dumps({"conversation": "Holiday plans"})
    )
    assert inv.error is None, inv.error
    assert app.assistant.switched == [conversation_store.session_path(tmp_path, sid)]
    app._async.calls[0][1]("finished")
    bad = _call(service, "TurnWith", "x", json.dumps({"conversation": "no such chat"}))
    assert bad.error[0].endswith("BadConversation")
    assert _call(service, "Turn", "still works").error is None


def test_turnwith_ephemeral_uses_a_throwaway_assistant(tmp_path, monkeypatch):
    from shani_chronoa.assistant import Assistant

    monkeypatch.setattr(Assistant, "handle", lambda *_args, **_kw: _Coro())
    conversations = tmp_path / "conversations"
    monkeypatch.setattr(conversation_store, "session_dir", lambda: conversations)
    app = _App()
    service = _service(app)
    inv = _call(
        service,
        "TurnWith",
        "one shot",
        json.dumps({"ephemeral": True, "conversation": "new"}),
    )
    assert inv.error is None, inv.error
    # The real assistant is untouched; a spare with session_path=None handled it.
    assert app.assistant.calls == []
    assert app.assistant.switched == []
    assert not conversations.exists()


def test_cancel_waits_for_cleanup_and_closes_its_approval():
    started, cleaning, release = (threading.Event() for _ in range(3))

    async def handle(text, sink):
        if text == "next":
            sink.fire("on_text", "next ")
            sink.fire("on_text", "answer")
            return "next answer"
        started.set()
        try:
            await asyncio.sleep(60)
        finally:
            cleaning.set()
            await asyncio.to_thread(release.wait, 5)
            sink._emit("reply", text="late chunk")

    app = _App()
    app.assistant.handle = handle
    app._async = AsyncBridge()
    service = _service(app)
    emitted = []
    service.emit_event = lambda payload: emitted.append(json.loads(payload))
    try:
        turn_id = _call(service, "Turn", "first").value[0]
        assert started.wait(2)
        done, resolve = agent_service.ask_bridge.make_event()
        service.register(turn_id, done, resolve)
        assert _call(service, "Cancel", turn_id).value == (True,)
        assert cleaning.wait(2)
        assert done.is_set() and done.chronoa_answer == ""
        assert _call(service, "Cancel", turn_id).value == (False,)
        assert (
            _call(service, "TurnWith", "next", '{"conversation": "new"}')
            .error[0]
            .endswith("Busy")
        )
        assert emitted == []
        release.set()
        _pump_until(lambda: bool(emitted) and emitted[-1]["event"] == "done")
        assert [e["event"] for e in emitted] == ["approval_closed", "notice", "done"]
        assert all(e["turn"] == turn_id for e in emitted)
        next_id = _call(service, "Turn", "next").value[0]
        _pump_until(
            lambda: emitted[-1]["turn"] == next_id and emitted[-1]["event"] == "done"
        )
        assert sum(e["event"] == "done" for e in emitted) == 2
        assert [e["text"] for e in emitted if e["event"] == "reply"] == [
            "next ",
            "answer",
        ]
    finally:
        release.set()
        app._async.shutdown()


def _pump_until(predicate):
    deadline = time.monotonic() + 4
    context = GLib.MainContext.default()
    while not predicate():
        assert time.monotonic() < deadline
        context.iteration(False)
        time.sleep(0.005)


def test_unexport_refuses_pending_approvals_and_new_turns():
    app = _App()
    service = _service(app)
    turn_id = _call(service, "Turn", "question").value[0]
    done, resolve = agent_service.ask_bridge.make_event()
    service.register(turn_id, done, resolve)

    service.unexport()

    assert done.is_set() and done.chronoa_answer == ""
    assert _call(service, "Approve", turn_id, "Allow").value == (False,)
    assert _call(service, "Turn", "next").error[0].endswith("Stopping")
    late, resolve_late = agent_service.ask_bridge.make_event()
    service.register(turn_id, late, resolve_late)
    assert late.is_set() and late.chronoa_answer == ""


def test_cancel_of_an_unknown_turn_is_a_plain_false():
    service = _service()
    assert _call(service, "Cancel", "turn-nope").value == (False,)


def test_plain_turn_still_uses_the_open_conversation():
    app = _App()
    service = _service(app)
    assert _call(service, "Turn", "ordinary").error is None
    assert app.assistant.calls[0][0] == "ordinary"
    assert app.assistant.switched == []


def test_terminal_stays_open_when_the_engine_refuses_a_concurrent_turn():
    from io import StringIO

    from shani_chronoa.tui.agent import AgentError
    from shani_chronoa.tui.app import Interactive
    from shani_chronoa.tui.render import Renderer

    class BusyClient:
        def turn(self, _text):
            raise AgentError("A Chronoa turn is already running.")

    output = StringIO()
    terminal = Interactive(BusyClient(), Renderer(output), stream=output)
    terminal.handle("second question")
    assert "A Chronoa turn is already running." in output.getvalue()
    assert not terminal.stop
    terminal.handle("/quit")
    assert terminal.stop
