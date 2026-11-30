"""The D-Bus service that owns dev.shani.chronoa.Agent.

A turn is a coroutine on the app's background asyncio loop; the tool loop
asks through ask_bridge, and while a turn runs that module's turn-bound
resolver routes the question here. Approve resolves it from whichever thread
called it.

**The events are the shell's shape, not the assistant's.** `EventSink` names
what the core emits (`on_tool_start`, `on_tool_finish`, `on_state`); a person
watching a panel needs one line per thing that happened, so the sink maps each
core event onto one JSON event and leaves the core's names out of the wire.
That mapping lives here rather than in the shell's bridge because this is the
side that knows what a tool call *was*; the bridge would only be guessing from
the same four fields.

Wire shape, all as `Event(json)`:

  {"turn": id, "event": "tool",      "text": "read_file · path=…", "tool": …, "args": …}
  {"turn": id, "event": "tool_done", "tool": …, "ok": true, "text": "…"}
  {"turn": id, "event": "reply",     "text": "chunk"}
  {"turn": id, "event": "state",     "state": "thinking"}
  {"turn": id, "event": "approval",  "id": id, "text": question,
                                     "options": ["Allow this once", …], "detail": preview}
  {"turn": id, "event": "approval_closed", "id": id}
  {"turn": id, "event": "notice",    "text": "…"}
  {"turn": id, "event": "selection", "record": …}
  {"turn": id, "event": "error",     "text": "…"}
  {"turn": id, "event": "done",      "text": ""}

`approval.id` is the turn id: the contract approves a *turn*, and the tool
loop asks one question at a time, so the id is unambiguous. `options` is the
list `ask()` was given, in order - the shell draws one button per option and
sends the chosen label back, because a decision like "Allow this session" only
means anything if it reaches `permissions.parse_reply` unchanged.
"""

from __future__ import annotations

import asyncio
import difflib
import json
import logging
import threading
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Optional

from gi.repository import Gio, GLib

from shani_chronoa import ask_bridge
from shani_chronoa.agent_contract import BUS_NAME, IFACE, PATH, XML
from shani_chronoa.events import EventSink

if TYPE_CHECKING:
    from shani_chronoa.ui_gtk.app.application import ChronoaApplication

logger = logging.getLogger(__name__)

_CANCELLED = object()


@dataclass
class _Turn:
    id: str
    task: asyncio.Task | None = None
    cancelling: bool = False
    close_approval: bool = False


#: What every Write is told before its instruction. The answer is pasted back
#: where the text was, so anything around it - a preamble, quotes, a note on
#: what changed - would land in someone's email.
WRITE_SYSTEM = (
    "You change text as asked. Reply with only the resulting text: no preamble, "
    "no explanation, no quotes or code fences around it. Keep the language of the "
    "text unless asked to translate, and keep names, numbers and links exactly."
)


#: Where FindFiles looks: the folders a person keeps their own things in
#: (XDG's, else the usual names), the ones that exist.
def find_roots():
    import os
    import pathlib

    home = pathlib.Path.home()
    out = []
    for var, name in (
        ("XDG_DOCUMENTS_DIR", "Documents"),
        ("XDG_DOWNLOAD_DIR", "Downloads"),
        ("XDG_DESKTOP_DIR", "Desktop"),
    ):
        p = pathlib.Path(os.environ.get(var) or home / name)
        if p.is_dir() and p not in out:
            out.append(p)
    return out


#: How old the file index may be before a FindFiles brings it up to date (in the background).
FIND_REINDEX_SECONDS = 600.0
#: The longest text one Write takes (a selection or a message, never a book).
WRITE_MAX_CHARS = 12000
#: How long a Write waits for the model before saying it did not finish.
WRITE_TIMEOUT_SECONDS = 180.0


def clean_written(reply: str) -> str:
    """The text a Write returns: without a thinking block, fences or wrapping quotes."""
    out = str(reply or "")
    if "</think>" in out:
        out = out.split("</think>")[-1]
    out = out.strip()
    if out.startswith("```") and out.endswith("```") and out.count("```") == 2:
        out = out[3:-3]
        out = (
            out.split("\n", 1)[1]
            if "\n" in out and not out.split("\n", 1)[0].strip().count(" ")
            else out
        )
        out = out.strip()
    for a, b in (('"', '"'), ("“", "”"), ("'", "'")):
        if (
            len(out) > 1
            and out.startswith(a)
            and out.endswith(b)
            and out.count(a) == 1 + (a == b)
        ):
            out = out[1:-1].strip()
    return out


#: How much of a tool's result travels over the bus. The result is for the
#: pill under the question, not for replaying the turn: a file read can be a
#: megabyte, and a D-Bus signal is not a file transfer.
TOOL_RESULT_PREVIEW = 400

#: How much of an approval preview travels. A diff of a large file is the one
#: thing this is for; past this the person is reading a wall, not a change.
PREVIEW_LIMIT = 1200


def _short(value, limit: int = 90) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _tool_line(name: str, arguments: object) -> str:
    """One line naming a tool call and the arguments that identify it."""
    if isinstance(arguments, dict) and arguments:
        pairs = ", ".join(
            f"{key}={_short(value, 40)}" for key, value in list(arguments.items())[:3]
        )
        return _short(f"{name} · {pairs}", 160)
    return name


def _preview_detail(preview: object) -> str:
    """An approval preview as bounded text the panel can draw.

    `tools.approval_preview` returns a dict for a command, a
    `(path, before, after)` triple for a file change, and None when there is
    nothing to show. json.dumps would draw the first two as one unreadable
    line, so each gets the shape a person can read: key by key for a command,
    a unified diff for a change.
    """
    if preview is None:
        return ""
    if isinstance(preview, dict):
        return "\n".join(
            f"{key}: {_short(value, 160)}"
            for key, value in preview.items()
            if value not in (None, "", False)
        )
    if isinstance(preview, (tuple, list)) and len(preview) == 3:
        path, before, after = (str(part) for part in preview)
        diff = list(
            difflib.unified_diff(
                before.splitlines(),
                after.splitlines(),
                fromfile="before",
                tofile="after",
                lineterm="",
                n=2,
            )
        )
        body = "\n".join(diff[2:]) if len(diff) > 2 else after
        text = f"{path}\n{body}" if body else path
        return text if len(text) <= PREVIEW_LIMIT else text[: PREVIEW_LIMIT - 1] + "…"
    return _short(preview, 300)


class _AgentSink(EventSink):
    """Turn events -> D-Bus Event signal, marshalled onto the GLib main loop.

    Subclasses `EventSink` rather than passing loose callbacks, because
    `Assistant.handle` fires `sink.fire("on_tool_start", …)` whether or not
    the object has that method - and an object without `fire` took the first
    tool call of every shell turn down with an AttributeError.
    """

    def __init__(self, service: "AgentService", turn_id: str) -> None:
        self._service = service
        self._turn_id = turn_id
        self.has_reply = False
        super().__init__(
            on_tool_start=self._on_tool_start,
            on_tool_finish=self._on_tool_finish,
            on_text=self._on_text,
            on_state=self._on_state,
            on_selection=self._on_selection,
            on_compaction=self._on_compaction,
            on_cloud_turn=self._on_cloud_turn,
        )

    @property
    def turn_id(self) -> str:
        return self._turn_id

    def _emit(self, event: str, **kw) -> None:
        payload = json.dumps(
            {"turn": self._turn_id, "event": event, **kw},
            ensure_ascii=False,
            default=str,
        )
        GLib.idle_add(self._service.emit_turn_event, self._turn_id, payload)

    # -- core events, one wire event each -------------------------------

    def _on_text(self, text: str) -> None:
        self.has_reply = self.has_reply or bool(text)
        self._emit("reply", text=text)

    def _on_tool_start(self, name: str, arguments: dict) -> None:
        self._emit("tool", text=_tool_line(name, arguments), tool=name, args=arguments)

    def _on_tool_finish(
        self, name: str, arguments: dict, result: str, ok: bool, artifacts: tuple
    ) -> None:
        self._emit(
            "tool_done",
            tool=name,
            text=_short(result, TOOL_RESULT_PREVIEW),
            ok=bool(ok),
        )

    def _on_state(self, state: str) -> None:
        # The core's states are the loop's ("tool_call"), the bar's are the
        # person's ("thinking"). Map the one that differs rather than making
        # every consumer learn both vocabularies.
        mapped = {"tool_call": "thinking"}.get(state, state)
        self._emit("state", state=mapped)

    def _on_selection(self, record) -> None:
        self._emit("selection", record=record)

    def _on_compaction(self, sentence: str) -> None:
        self._emit("notice", text=sentence)

    def _on_cloud_turn(self, provider: str) -> None:
        self._emit("notice", text=f"A cloud provider answered this turn: {provider}")

    # -- approvals ------------------------------------------------------

    def ask(self, question: str, options: list, preview=None, kind: str = "greet"):
        """Emit an approval, register it, and return the wait `ask()` uses."""
        done, resolve = ask_bridge.make_event()
        stale = self._service.register(self._turn_id, done, resolve)
        if done.is_set():
            return done, resolve
        # A second question for one turn: the tool loop asks one at a time, so
        # the earlier wait is stale. Wake it rather than leaving it to time out,
        # and take its card down before drawing the new one - both are the same
        # turn id, so order is what keeps them apart.
        if stale is not None:
            stale.chronoa_answer = ""  # type: ignore[attr-defined]
            stale.set()
            self._emit("approval_closed", id=self._turn_id)
        done.chronoa_closed = lambda: self._service.forget(  # type: ignore[attr-defined]
            self._turn_id, done, self._emit_closed
        )
        self._emit(
            "approval",
            id=self._turn_id,
            text=question,
            options=[str(option) for option in options],
            detail=_preview_detail(preview),
            kind=kind,
        )
        return done, resolve

    def _emit_closed(self) -> None:
        self._emit("approval_closed", id=self._turn_id)


class AgentService:
    """Owns dev.shani.chronoa.Agent on the session bus."""

    def __init__(self, app: "ChronoaApplication") -> None:
        self._app = app
        self._pending: "dict[str, tuple[threading.Event, Callable[[str], None]]]" = {}
        self._turn: _Turn | None = None
        self._lock = threading.Lock()
        self._closed = False
        self._owner = None
        self._registration = None
        self._connection: Optional[Gio.DBusConnection] = None

    # -- the two methods ------------------------------------------------

    def Turn(
        self, connection, sender, path, interface, method, params, invocation
    ) -> None:
        text = str(params.unpack()[0] or "").strip()
        if not text:
            invocation.return_dbus_error(
                "org.freedesktop.DBus.Error.InvalidArgs",
                "Turn needs text to start a turn",
            )
            return
        turn = self._reserve_turn(invocation)
        if turn is None:
            return
        sink = _AgentSink(self, turn.id)
        try:
            coro = self._app.assistant.handle(text, sink=sink)
            self._launch(turn, sink, coro)
        except Exception as exc:  # noqa: BLE001 - reported to the caller
            self._start_failed(turn, invocation, exc)
            return
        invocation.return_value(GLib.Variant("(s)", (turn.id,)))

    def _reserve_turn(self, invocation) -> _Turn | None:
        with self._lock:
            closed = self._closed
            if not closed and self._turn is None:
                turn = _Turn("turn-" + uuid.uuid4().hex[:12])
                self._turn = turn
                return turn
        if closed:
            self._reply_stopping(invocation)
            return None
        invocation.return_dbus_error(
            "dev.shani.chronoa.Error.Busy",
            "A Chronoa turn is already running. Wait for it to finish or cancel it.",
        )
        return None

    @staticmethod
    def _reply_stopping(invocation) -> None:
        invocation.return_dbus_error(
            "dev.shani.chronoa.Error.Stopping",
            "Chronoa's engine is shutting down.",
        )

    def _start_failed(self, turn: _Turn, invocation, exc: Exception) -> None:
        with self._lock:
            if self._turn is turn:
                self._turn = None
        logger.error("agent turn %s could not start", turn.id, exc_info=exc)
        invocation.return_dbus_error(
            "dev.shani.chronoa.Error.TurnFailed", f"{type(exc).__name__}: {exc}"
        )

    async def _run_turn(self, turn: _Turn, sink: _AgentSink, coro):
        with self._lock:
            turn.task = asyncio.current_task()
            cancelled = turn.cancelling
        if cancelled:
            coro.close()
            return _CANCELLED
        try:
            result = await coro
            if isinstance(result, str) and result and not sink.has_reply:
                sink.fire("on_text", result)
            return result
        except asyncio.CancelledError:
            # The assistant has unwound its history before the bus emits done.
            return _CANCELLED

    def _launch(self, turn: _Turn, sink: "_AgentSink", coro) -> None:
        """Schedule a turn with its approval resolver bound to that turn only.

        **Bound only while the turn is scheduled.** The async bridge copies the
        context before the task runs, and the assistant copies it again into the
        tool thread, so the question a tool asks finds this turn's resolver - and
        no other turn can. Cancel targets the asyncio task, so the bridge's
        completion callback runs after the assistant unwinds.
        """
        runner = self._run_turn(turn, sink, coro)
        with ask_bridge.turn_resolver(sink.ask):
            try:
                with self._lock:
                    if self._closed:
                        raise RuntimeError("Chronoa's engine is shutting down")
                    self._app._async.run(
                        runner, lambda result: self._on_done(turn, result)
                    )
            except Exception:
                runner.close()
                coro.close()
                raise

    # -- TurnWith: attachments, conversation and one-shot turns ----------

    def TurnWith(
        self, connection, sender, path, interface, method, params, invocation
    ) -> None:
        """A turn with options: a conversation, files, or no saved history.

        `options_json` is one JSON object with optional keys:

        - `conversation`: `""` (the open one), `"new"`, or an id/title from
          `Inventory("conversations")`.
        - `paths`: file paths to attach (the block the GTK paperclip adds).
        - `ephemeral`: true for a one-shot answer the conversation never keeps.

        Additive: plain Turn still means "the open conversation, no files, keep
        the answer", and nothing here changes that path.
        """
        text, options_json = (str(value or "") for value in params.unpack())
        text = text.strip()
        if not text:
            invocation.return_dbus_error(
                "org.freedesktop.DBus.Error.InvalidArgs",
                "TurnWith needs text to start a turn",
            )
            return
        try:
            options = json.loads(options_json or "{}")
        except (TypeError, ValueError) as exc:
            invocation.return_dbus_error(
                "org.freedesktop.DBus.Error.InvalidArgs",
                f"TurnWith options are not JSON: {exc}",
            )
            return
        if not isinstance(options, dict):
            invocation.return_dbus_error(
                "org.freedesktop.DBus.Error.InvalidArgs",
                "TurnWith options must be a JSON object",
            )
            return
        paths = options.get("paths") or []
        if not isinstance(paths, (list, tuple)):
            invocation.return_dbus_error(
                "org.freedesktop.DBus.Error.InvalidArgs",
                "TurnWith paths must be a list",
            )
            return

        turn = self._reserve_turn(invocation)
        if turn is None:
            return
        try:
            assistant = self._assistant_for_options(options)
        except (ValueError, LookupError) as exc:
            with self._lock:
                self._turn = None
            invocation.return_dbus_error(
                "dev.shani.chronoa.Error.BadConversation", str(exc)
            )
            return
        except Exception as exc:
            self._start_failed(turn, invocation, exc)
            return
        sink = _AgentSink(self, turn.id)
        try:
            augmented = text
            if paths:
                from shani_chronoa import attachments

                augmented += attachments.block(attachments.accept(paths, []))
            coro = assistant.handle(augmented, sink=sink)
            self._launch(turn, sink, coro)
        except Exception as exc:  # noqa: BLE001 - reported to the caller
            self._start_failed(turn, invocation, exc)
            return
        invocation.return_value(GLib.Variant("(s)", (turn.id,)))

    def _assistant_for_options(self, options: dict):
        """Which assistant handles a TurnWith: the open one, a new/resumed
        one, or a throwaway with no transcript for an ephemeral question."""
        from shani_chronoa import conversation_store

        assistant = self._app.assistant
        if options.get("ephemeral"):
            from shani_chronoa.assistant import Assistant

            return Assistant(
                self._app.llm,
                percept_store=getattr(assistant, "percept_store", None),
                context_builder=getattr(assistant, "context_builder", None),
                session_path=None,
                config=getattr(assistant, "config", None),
            )
        conversation = str(options.get("conversation") or "")
        if conversation == "new":
            root = conversation_store.session_dir()
            sid = conversation_store.new_session(root)
            assistant.switch_session(conversation_store.session_path(root, sid))
        elif conversation:
            root = conversation_store.session_dir()
            sid = conversation_store.switch(root, conversation)
            if not sid:
                raise ValueError(f"no conversation matches {conversation!r}")
            assistant.switch_session(conversation_store.session_path(root, sid))
        return assistant

    # -- Cancel: stop a turn that is still running -----------------------

    def Cancel(
        self, connection, sender, path, interface, method, params, invocation
    ) -> None:
        """Stop a running turn; also closes its pending approval, if any.

        Assistant.handle repairs the turn's history when it sees CancelledError,
        so a cancelled tool batch leaves no orphaned call in the transcript. A
        done event follows once that repair has finished.
        """
        turn_id = str(params.unpack()[0] or "")
        with self._lock:
            turn = self._turn
            if (
                turn is not None
                and turn.id == turn_id
                and not turn.cancelling
                and (turn.task is None or not turn.task.done())
            ):
                task = turn.task
                turn.cancelling = True
                entry = self._pending.pop(turn_id, None)
                turn.close_approval = entry is not None
            else:
                turn = None
        if turn is None:
            invocation.return_value(GLib.Variant("(b)", (False,)))
            return
        if task is not None:
            task.get_loop().call_soon_threadsafe(task.cancel)
        if entry is not None:
            entry[1]("")  # no answer: a cancelled turn must not look approved
        invocation.return_value(GLib.Variant("(b)", (True,)))

    def Approve(
        self, connection, sender, path, interface, method, params, invocation
    ) -> None:
        """Approve or reject a pending turn.

        **No Python caller in this tree**: this is a D-Bus method invoked by
        clients over the session bus, so the enforcement scan has no caller to
        find. Only the test server and the real client call it.
        """
        turn_id, decision = params.unpack()
        with self._lock:
            entry = self._pending.pop(turn_id, None)
        if entry is None:
            invocation.return_value(GLib.Variant("(b)", (False,)))
            return
        entry[1](decision)
        invocation.return_value(GLib.Variant("(b)", (True,)))

    # -- Write: text in, text out, with no tools and no conversation ----

    def Write(
        self, connection, sender, path, interface, method, params, invocation
    ) -> None:
        """Transform a piece of text the way `instruction` says, and return it.

        The shell's writing tools (proofread, rewrite, shorter, ...), its smart
        replies and its file naming all come here. **Not a turn:** a turn picks
        context, may call tools and lands in the conversation, all wrong for
        "proofread this sentence" - so this is the model and nothing else,
        with the same model choice (local first) the turns make. Runs off the
        main loop (`export` dispatches every method that way), so waiting for
        the model blocks no one.
        """
        instruction, text = (str(v or "") for v in params.unpack())
        if not instruction.strip():
            invocation.return_dbus_error(
                "org.freedesktop.DBus.Error.InvalidArgs", "Write needs an instruction"
            )
            return
        llm = getattr(self._app, "llm", None)
        if llm is None:
            invocation.return_dbus_error(
                "dev.shani.chronoa.Error.NoModel",
                "Chronoa has no model to write with yet",
            )
            return
        messages = [
            {"role": "system", "content": WRITE_SYSTEM},
            {
                "role": "user",
                "content": instruction.strip()
                + "\n\n<text>\n"
                + text[:WRITE_MAX_CHARS]
                + "\n</text>",
            },
        ]
        logger.info("write: %r on %d characters", instruction[:60], len(text))
        try:
            # chat_message: what every client has (the local one has no chat())
            message = self._app._async.run(llm.chat_message(messages)).result(
                timeout=WRITE_TIMEOUT_SECONDS
            )
            reply = (
                message.get("content", "")
                if isinstance(message, dict)
                else str(message or "")
            )
        except Exception as exc:  # noqa: BLE001 - the caller is told, in words
            invocation.return_dbus_error(
                "dev.shani.chronoa.Error.WriteFailed", f"{type(exc).__name__}: {exc}"
            )
            return
        invocation.return_value(GLib.Variant("(s)", (clean_written(reply),)))

    # -- FindFiles: the person's files by meaning (file_index) --------

    def FindFiles(
        self, connection, sender, path, interface, method, params, invocation
    ) -> None:
        """`{"how", "hits": [{path, kind, size, excerpt}], "indexing"}` as JSON.

        The shell's launcher asks this for "the electricity bill from March":
        file_index's own search over the folders a person keeps things in
        (FIND_ROOTS), by meaning when the embedding model answers and by
        keyword when it does not - and `how` says which, as the skill does. An
        index older than FIND_REINDEX_SECONDS is brought up to date in the
        background (incremental: unchanged files are not re-read), so the
        search answers now from what is there and better next time.
        """
        query, limit = params.unpack()
        query = str(query or "").strip()
        limit = min(max(int(limit or 8), 1), 25)
        if len(query) < 3:
            invocation.return_value(
                GLib.Variant(
                    "(s)", (json.dumps({"how": "", "hits": [], "indexing": False}),)
                )
            )
            return
        from shani_chronoa import file_index

        hits, how = [], ""
        for root in find_roots():
            try:
                got, how = file_index.search(root, query, limit=limit, embed=True)
            except Exception as exc:  # noqa: BLE001 - one folder's trouble is not the search's
                logger.info("find files in %s: %s", root, exc)
                continue
            hits.extend(dict(h, root=str(root)) for h in got)
        indexing = self._reindex_if_stale()
        out = {"how": how, "hits": hits[:limit], "indexing": indexing}
        invocation.return_value(GLib.Variant("(s)", (json.dumps(out),)))

    # -- Inventory: read-only facts for a shell's panels ------------------

    def Inventory(
        self, connection, sender, path, interface, method, params, invocation
    ) -> None:
        """One bounded JSON section for a panel the shell draws itself.

        Conversion and skills models, routines, triggers, privacy switches,
        senses, memory and engine status all used to be read by GTK panels
        importing the stores directly. A shell on another edition gets the
        same facts here instead, with no UI code in the engine and no new
        write path around the skill whitelist. An unknown section is an
        error in the JSON, never a blank panel presented as "nothing there".
        """
        from shani_chronoa import inventory

        section = str(params.unpack()[0] or "")
        invocation.return_value(GLib.Variant("(s)", (inventory.to_json(section),)))

    # None, never 0.0: time.monotonic() counts from boot, so for the first ten minutes
    # after a boot 0.0 looked fresh and the index was never built (measured: 350 s)
    _last_index = None
    _index_lock = threading.Lock()

    def _reindex_if_stale(self) -> bool:
        import time

        last = AgentService._last_index
        if (
            last is not None and time.monotonic() - last < FIND_REINDEX_SECONDS
        ) or not AgentService._index_lock.acquire(blocking=False):
            return False
        AgentService._last_index = time.monotonic()

        def run():
            from shani_chronoa import file_index

            try:
                for root in find_roots():
                    file_index.index_directory(root, embed=True)
            except Exception:  # noqa: BLE001 - logged; the next search tries again
                logger.exception("indexing for FindFiles")
            finally:
                AgentService._index_lock.release()

        threading.Thread(target=run, name="find-files-index", daemon=True).start()
        return True

    def _on_done(self, turn: _Turn, result) -> None:
        with self._lock:
            if self._turn is not turn:
                return
            self._turn = None
            entry = self._pending.pop(turn.id, None)
        if entry is not None:
            entry[1]("")
        if turn.close_approval or entry is not None:
            self.emit_event(
                json.dumps({"turn": turn.id, "event": "approval_closed", "id": turn.id})
            )
        if turn.cancelling or result is _CANCELLED:
            self.emit_event(
                json.dumps(
                    {"turn": turn.id, "event": "notice", "text": "Turn cancelled"}
                )
            )
            self.emit_event(
                json.dumps({"turn": turn.id, "event": "done", "text": "cancelled"})
            )
            return
        if isinstance(result, Exception):
            self.emit_event(
                json.dumps(
                    {
                        "turn": turn.id,
                        "event": "error",
                        "text": f"{type(result).__name__}: {result}",
                    }
                )
            )
        self.emit_event(json.dumps({"turn": turn.id, "event": "done"}))

    def emit_turn_event(self, turn_id: str, payload: str) -> bool:
        with self._lock:
            turn = self._turn
            if turn is not None and turn.id == turn_id and not turn.cancelling:
                self.emit_event(payload)
        return False

    def emit_event(self, payload: str) -> bool:
        connection = self._connection
        if connection is None:
            return False
        connection.emit_signal(
            None, PATH, IFACE, "Event", GLib.Variant("(s)", (payload,))
        )
        return False

    # -- the resolver ask_bridge binds to a turn ------------------------

    def register(
        self, turn_id: str, done: threading.Event, resolve: Callable[[str], None]
    ) -> "Optional[threading.Event]":
        """Register one turn's approval wait; return a stale one it replaces."""
        with self._lock:
            turn = self._turn
            active = turn is not None and turn.id == turn_id and not turn.cancelling
            if active:
                stale = self._pending.get(turn_id)
                self._pending[turn_id] = (done, resolve)
        if not active:
            resolve("")
            return None
        if stale is not None and stale[0] is not done:
            return stale[0]
        return None

    def forget(
        self, turn_id: str, done: threading.Event, closed: Callable[[], None]
    ) -> None:
        """Drop a wait that stopped waiting, telling the shell if it was live."""
        with self._lock:
            current = self._pending.get(turn_id)
            if current is None or current[0] is not done:
                return
            self._pending.pop(turn_id, None)
        closed()

    def resolve(self, turn_id: str, decision: str) -> bool:
        with self._lock:
            entry = self._pending.pop(turn_id, None)
        if entry is None:
            return False
        entry[1](decision)
        return True

    # -- bus export -----------------------------------------------------

    def _dispatch(
        self, connection_, sender, path, interface, method, params, invocation
    ):
        with self._lock:
            closed = self._closed
        if closed:
            self._reply_stopping(invocation)
            return
        handler = getattr(self, method, None)
        if handler is None:
            invocation.return_dbus_error(
                "org.freedesktop.DBus.Error.UnknownMethod",
                f"{interface} has no method {method!r}",
            )
            return
        if method in ("ConversationsResume", "ConversationsDelete"):
            with self._lock:
                if self._turn is None:
                    handler(
                        connection_, sender, path, interface, method, params, invocation
                    )
                    return
            invocation.return_dbus_error(
                "dev.shani.chronoa.Error.Busy",
                "Wait for the current turn to finish before changing conversations.",
            )
            return
        handler(connection_, sender, path, interface, method, params, invocation)

    @staticmethod
    def _name_has_owner(connection: Gio.DBusConnection, name: str) -> bool:
        """Whether another client already owns a well-known name on this bus.

        A failed query answers False: a bus with no daemon, or one refusing the
        call, is not evidence that somebody owns the Agent name, and the
        caller must then try to own it itself rather than silently going quiet.
        """
        try:
            reply = connection.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "NameHasOwner",
                GLib.Variant("(s)", (name,)),
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
            return bool(reply.unpack()[0])
        except Exception:  # noqa: BLE001 - a bus that will not answer owns nothing we can see
            logger.debug("NameHasOwner(%s) failed", name, exc_info=True)
            return False

    def export(self, *, yield_to_owner: bool = False) -> bool:
        """Export the Agent and take its bus name. False means it yielded.

        The GTK desktop app calls this with the default: it is the Agent on a
        desktop session. The headless engine passes `yield_to_owner=True`, so
        when a desktop app is already on the bus it stays a client instead of
        the two REPLACE-ing the name back and forth. Both orders end with one
        owner - the desktop app whenever it is running, the engine otherwise.
        """
        from shani_chronoa.gateway import off_the_main_loop

        node = Gio.DBusNodeInfo.new_for_xml(XML)
        connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        if yield_to_owner and self._name_has_owner(connection, BUS_NAME):
            logger.info("agent %s already owned; engine stays a client", BUS_NAME)
            return False
        with self._lock:
            self._closed = False
            self._connection = connection

        def dispatch(connection_, sender, path, interface, method, params, invocation):
            call = (connection_, sender, path, interface, method, params, invocation)
            off_the_main_loop(lambda: self._dispatch(*call), f"agent-{method}")

        self._registration = self._connection.register_object(
            PATH, node.interfaces[0], dispatch, None, None
        )
        self._owner = Gio.bus_own_name_on_connection(
            self._connection,
            BUS_NAME,
            Gio.BusNameOwnerFlags.REPLACE | Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT,
            None,
            None,
        )
        logger.info("agent interface requested at %s (%s)", PATH, BUS_NAME)
        return True

    def unexport(self) -> None:
        # Refuse outstanding approvals before the owner shuts down its async
        # worker. A blocking approval thread otherwise waits until its timeout.
        with self._lock:
            self._closed = True
            if self._turn is not None:
                self._turn.cancelling = True
                self._turn = None
            pending = tuple(self._pending.values())
            self._pending.clear()
            connection, registration = self._connection, self._registration
            self._connection = self._registration = None
        for _, resolve in pending:
            resolve("")

        if self._owner is not None:
            Gio.bus_unown_name(self._owner)
            self._owner = None
        if registration is not None and connection is not None:
            try:
                connection.unregister_object(registration)
            except Exception:
                logger.debug("agent object already gone", exc_info=True)


# -- the additive capability surface ----------------------------------
#
# Every capability's logic lives in a GTK-free `engine_ops` module; this is
# only the wire adapter: unpack the D-Bus args, call one function, return one
# JSON string. The method names and signatures come from the same table the
# two clients read (`agent_capabilities.py`), so a new method cannot be added
# to the bus without appearing in the parity test.


def _ops():
    from shani_chronoa import engine_ops

    return engine_ops


def _settings_list(app, args):
    return {"items": _ops().settings.rows()}


def _settings_get(app, args):
    return _ops().settings.get(args[0])


def _settings_set(app, args):
    name, value, confirm = args
    data = _ops().settings.set(name, value, confirm=bool(confirm))
    # A secret is a presence, never a value on the wire or in a log line.
    if data.get("secret") or str(name).endswith("-api-key"):
        data["value"] = "<set>"
    return data


def _settings_preset(app, args):
    name, confirm = args
    return _ops().settings.preset(name, confirm=bool(confirm))


def _settings_email(app, args):
    values_json, confirm = args
    try:
        values = json.loads(values_json or "{}")
    except (TypeError, ValueError) as exc:
        return {"error": f"email details are not JSON: {exc}"}
    if not isinstance(values, dict):
        return {"error": "email details must be a JSON object"}
    data = _ops().settings.email(values, confirm=bool(confirm))
    # Never echo a password back, even in a success message.
    return {k: v for k, v in data.items() if "password" not in k and k != "value"}


def _models_list(app, args):
    return _ops().models.list_models()


def _models_use(app, args):
    name, confirm = args
    return _ops().models.use(name, confirm=bool(confirm))


def _setup_state(app, args):
    return _ops().setup.state()


def _setup_step(app, args):
    step, value, confirm = args
    return _ops().setup.step(step, value, confirm=bool(confirm))


def _conversations_list(app, args):
    return {"items": _ops().conversations.list_sessions()}


def _conversations_resume(app, args):
    return _ops().conversations.resume(args[0], app=app)


def _conversations_rename(app, args):
    return _ops().conversations.rename(args[0], args[1])


def _conversations_delete(app, args):
    return _ops().conversations.delete(args[0], confirm=bool(args[1]))


def _memory_list(app, args):
    return _ops().memory.list_memory()


def _memory_decide(app, args):
    return _ops().memory.decide(args[0], args[1], confirm=bool(args[2]))


def _routines_list(app, args):
    return {"items": _ops().automation.routines()}


def _routines_run(app, args):
    return _ops().automation.run_routine(args[0])


def _triggers_list(app, args):
    return {"items": _ops().automation.triggers()}


def _notices_list(app, args):
    return {"items": _ops().automation.notices()}


def _notices_dismiss(app, args):
    return _ops().automation.dismiss_notice(args[0])


def _voice_engines(app, args):
    return _ops().voice.engines()


def _activity_list(app, args):
    return _ops().health.activity()


def _diagnostics_probe(app, args):
    return _ops().health.probe()


#: Method name -> the one engine call behind it. `SettingsSet preset` and
#: `SettingsSet email` are settings writes with a named group, not separate
#: methods: the person still sees one `/settings set` path.
_CAPABILITY_HANDLERS = {
    "SettingsList": _settings_list,
    "SettingsGet": _settings_get,
    "SettingsSet": _settings_set,
    "SettingsPreset": _settings_preset,
    "SettingsEmail": _settings_email,
    "ModelsList": _models_list,
    "ModelsUse": _models_use,
    "SetupState": _setup_state,
    "SetupStep": _setup_step,
    "Conversations": _conversations_list,
    "ConversationsResume": _conversations_resume,
    "ConversationsRename": _conversations_rename,
    "ConversationsDelete": _conversations_delete,
    "MemoryList": _memory_list,
    "MemoryDecide": _memory_decide,
    "Routines": _routines_list,
    "RoutinesRun": _routines_run,
    "Triggers": _triggers_list,
    "Notices": _notices_list,
    "NoticesDismiss": _notices_dismiss,
    "VoiceEngines": _voice_engines,
    "Activity": _activity_list,
    "DiagnosticsProbe": _diagnostics_probe,
}


def _capability_handler(name: str, fn):
    def handler(self, connection, sender, path, interface, method, params, invocation):
        try:
            data = fn(self._app, params.unpack())
        except Exception as exc:  # noqa: BLE001 - the caller is told, in words
            logger.exception("Agent.%s failed", name)
            invocation.return_dbus_error(
                "dev.shani.chronoa.Error.CapabilityFailed",
                f"{type(exc).__name__}: {exc}",
            )
            return
        payload = json.dumps(data, ensure_ascii=False, default=str)
        invocation.return_value(GLib.Variant("(s)", (payload,)))

    handler.__name__ = name
    return handler


for _method_name, _method_fn in _CAPABILITY_HANDLERS.items():
    setattr(AgentService, _method_name, _capability_handler(_method_name, _method_fn))
