"""The inline terminal view: the conversation in the terminal's own scrollback.

Finished blocks (what the person said, a tool line, a reply, a command's
output) are printed once, above, and stay there - the terminal scrolls,
selects and copies them as it does any output. Only a small live area at the
bottom is redrawn: the reply as it streams, an approval, a spinner with the
seconds, the slash-command menu, the prompt and a status line. This is how the
coding agents people already use behave (Codex, Claude Code, pi): nothing is
hidden behind an alternate screen, and a narrow terminal loses nothing.

It is a view, like `view.FullScreenView`: `app.Inline` keeps the commands,
turns, consent rules and the transcript; this only draws them and reads keys.
Standard library only (ANSI escapes, termios).
"""

from __future__ import annotations

import time
import tty
import termios
from collections import deque

from shani_chronoa.tui import chat, commands, layout, modal
from shani_chronoa.tui.canvas import sanitize
from shani_chronoa.tui.fullscreen import Screen
from shani_chronoa.tui.loader import PanelLoader

_STYLES = {
    "bold": "\x1b[1m", "dim": "\x1b[2m", "accent": "\x1b[1;36m", "success": "\x1b[32m",
    "warning": "\x1b[1;33m", "error": "\x1b[1;31m", "code": "\x1b[36m", "italic": "\x1b[3m",
    "selected": "\x1b[1;7m",
}
_RESET = "\x1b[0m"
_SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
PROMPT = "› "
REPLY_ROWS = 12          # the streaming reply shows its last rows; the whole of it lands above when done
MENU_ROWS = 7


class InlineScreen(Screen):
    """Raw keys and bracketed paste, but no alternate screen: output stays in scrollback."""

    def enter(self) -> None:
        if not self.isatty:
            return
        self._saved = termios.tcgetattr(self._fd)
        tty.setraw(self._fd)
        self._stream.write("\x1b[?2004h")
        self._stream.flush()
        self._in_alternate = True          # the base class's "entered" flag

    def exit(self) -> None:
        if not self._in_alternate:
            return
        self._stream.write("\x1b[?2004l\x1b[?25h")
        self._stream.flush()
        if self._saved is not None:
            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._saved)
        self._in_alternate = False


class InlineView:
    def __init__(self, app, screen: InlineScreen, stream, *, color: bool = True) -> None:
        self.app = app
        self.screen = screen
        self.stream = stream
        self.color = color
        self.loader = PanelLoader(app.client, ("status",))
        self.committed = 0                 # transcript lines already printed above
        self.live = 0                      # rows of live area on screen now
        self.prompt_row = 0                # which of them holds the prompt (the cursor's row)
        self.dirty = True
        self.modal = None
        self._answer = None
        self.completion: list = []
        self.completion_index = 0
        self._pending = deque()
        self._quit_armed = 0.0
        self._busy_since = 0.0
        self._frame = -1

    # -- styled text ---------------------------------------------------------

    def _paint(self, spans) -> str:
        out = []
        for text, style in spans:
            text = sanitize(text)
            if self.color and style in _STYLES and text:
                out.append(_STYLES[style] + text + _RESET)
            else:
                out.append(text)
        return "".join(out)

    @staticmethod
    def _fit(spans, width: int):
        """The spans cut to `width` columns: a live row that wrapped would
        throw off the count of rows to erase on the next frame."""
        out, used = [], 0
        for text, style in spans:
            text = sanitize(text)
            room = width - used
            if room <= 0:
                break
            if layout.columns(text) > room:
                text = layout.clip(text, room)
            out.append((text, style))
            used += layout.columns(text)
        return out

    def _width(self) -> int:
        return max(20, self.screen.size()[0])

    # -- the live area ---------------------------------------------------------

    def _rule(self, width) -> tuple:
        return (("─" * (width - 1), "dim"),)

    def _live_rows(self, width: int):
        """[(spans), ...] for the live area, and the index of the prompt row."""
        rows: list = []
        app = self.app
        if self.modal is not None:
            rows.extend(self._modal_rows(width - 1))
        if app.session is not None and self.modal is None:
            secs = int(time.monotonic() - self._busy_since) if self._busy_since else 0
            spin = _SPIN[int(time.monotonic() * 10) % len(_SPIN)]
            what = {"thinking": "Thinking", "replying": "Writing", "cancelling": "Stopping"}.get(app.state, "Working")
            rows.append(((spin + " ", "accent"), (f"{what}… {secs}s", "bold"), (" · Esc to stop", "dim")))
        if self.completion:
            start = max(0, self.completion_index - MENU_ROWS + 1)
            for i, match in enumerate(self.completion[start:start + MENU_ROWS], start):
                entry = commands.COMMANDS.get(match.lstrip("/"))
                about = entry.help if entry else ""
                mark = "› " if i == self.completion_index else "  "
                rows.append(((mark + match, "selected" if i == self.completion_index else "accent"),
                             (("  " + about) if about else "", "dim")))
        rows.append(self._rule(width))
        prompt_index = len(rows)
        rows.append(self._prompt_spans(width - 1))
        rows.append(self._rule(width))
        rows.append(self._footer(width - 1))
        # the streaming reply goes on top, as much of its tail as the screen has room for
        reply = app.transcript.reply
        if reply:
            room = min(REPLY_ROWS, self.screen.size()[1] - len(rows) - 3)
            body = list(chat.render("reply", reply, width - 1))
            if room < 1:
                body = []
            elif len(body) > room + 1:
                body = [body[0], (("…", "dim"),)] + body[-room:]
            rows[:0] = body
            prompt_index += len(body)
        return rows, prompt_index

    def _prompt_spans(self, width: int):
        editor = self.app.editor
        if not editor.value:
            hint = "Ask Chronoa, or type / for commands"
            if self.app.session is not None:
                hint = "Type ahead - sent when this answer is done"
            return ((PROMPT, "accent"), (hint, "dim"))
        room = width - len(PROMPT)
        value, cursor = editor.value, editor.cursor
        start = max(0, cursor - room + 1)
        return ((PROMPT, "accent"), (value[start:start + room], ""))

    def _footer(self, width: int):
        app = self.app
        if time.monotonic() - self._quit_armed < 1.5 and not app.editor.value:
            text = "Press Ctrl+C again to quit"
        elif self.modal is not None:
            text = ""
        elif self.completion:
            text = "↑↓ choose · Tab fill · Enter run · Esc close"
        elif app.editor.value.startswith("/") or "@" in app.editor.value:
            text = "Tab complete · Enter send"
        else:
            text = "/ commands · @ files · Esc stop · Ctrl+C twice quits"
        model = app.model if app.model and app.model != "engine unavailable" else ""
        left = f"{model} · " if model else ""
        return ((layout.clip(left + text, width), "dim"),)

    def _modal_rows(self, width: int):
        m = self.modal
        rows: list = []
        if isinstance(m, modal.ApprovalModal):
            rows.append((("Allow this?", "warning"),))
            for line in layout.wrap(sanitize(m.text), width)[:6]:
                rows.append(((line, "bold"),))
            detail = [row for line in str(m.detail or "").splitlines()
                      for row in layout.wrap(sanitize(line), width - 2)]
            for line in detail[:8]:
                rows.append((("  " + line, "dim"),))
            if len(detail) > 8:
                rows.append((("  … %d more lines" % (len(detail) - 8), "dim"),))
            for i, option in enumerate(m.options):
                sel = i == m.index
                rows.append(((("› " if sel else "  ") + f"{i + 1}) {option}", "selected" if sel else ""),))
            # the readiness marker scripts (and the pty tests) wait for
            rows.append(((f"  choice [{m.index + 1}]: a number answers · ↑↓ Enter · Esc refuses", "dim"),))
        elif isinstance(m, modal.ConfirmModal):
            for line in layout.wrap(sanitize(m.prompt), width):
                rows.append(((line, "warning"),))
            rows.append((("Continue? y / n (Enter is yes, Esc is no)", "dim"),))
        elif isinstance(m, modal.SecretModal):
            for line in layout.wrap(sanitize(m.prompt), width):
                rows.append(((line, "warning"),))
            rows.append((("•" * len(m.value) + "  (hidden · Enter done · Esc cancels)", "dim"),))
        return rows

    # -- drawing ---------------------------------------------------------------

    def _erase(self, out: list) -> None:
        if self.live:
            if self.prompt_row:
                out.append(f"\x1b[{self.prompt_row}A")
            out.append("\r\x1b[J")
        self.live = 0

    def draw(self) -> None:
        if not self.screen.isatty:
            return
        width = self._width()
        app = self.app
        if app.session is not None and not self._busy_since:
            self._busy_since = time.monotonic()
        elif app.session is None:
            self._busy_since = 0.0
        out = ["\x1b[?2026h\x1b[?25l"]
        self._erase(out)
        # newly finished blocks go above, once, at the width they were finished at
        lines, kinds = app.transcript.lines, app.transcript.kinds
        self.committed = min(self.committed, len(lines))
        while self.committed < len(lines):
            i = self.committed
            kind = kinds.get(i, "")
            text = lines[i]
            if kind in ("user", "reply") and i:
                out.append("\r\n")
            for row in chat.rows(kind, text, width - 1):
                out.append(self._paint(row) + "\x1b[K\r\n")
            self.committed += 1
        rows, prompt_index = self._live_rows(width)
        for n, row in enumerate(rows):
            out.append(self._paint(self._fit(row, width - 1)) + "\x1b[K")
            if n < len(rows) - 1:
                out.append("\r\n")
        self.live = len(rows)
        # the cursor goes back to the prompt, where the person types
        up = len(rows) - 1 - prompt_index
        if up:
            out.append(f"\x1b[{up}A")
        self.prompt_row = prompt_index
        col = self._cursor_col(width)
        out.append(f"\r\x1b[{col}C" if col else "\r")
        out.append("\x1b[?25h" if self.modal is None else "\x1b[?25l")
        out.append("\x1b[?2026l")
        self.stream.write("".join(out))
        self.stream.flush()
        self.dirty = False
        self._frame = int(time.monotonic() * 10)

    def _cursor_col(self, width: int) -> int:
        editor = self.app.editor
        if not editor.value:
            return len(PROMPT)
        room = width - 1 - len(PROMPT)
        start = max(0, editor.cursor - room + 1)
        return len(PROMPT) + layout.columns(editor.value[start:editor.cursor])

    def _leave(self) -> None:
        out = []
        self._erase(out)
        self.stream.write("".join(out))
        self.stream.flush()

    # -- the loop ----------------------------------------------------------------

    def run(self) -> int:
        self.screen.enter()
        self.loader.start()
        try:
            self.stream.write(self._paint(((" Chronoa ", "accent"), ("— in the terminal. /help for commands.", "dim"))) + "\r\n\r\n")
            while not self.app.stop:
                self._take_status()
                if self.dirty or self._frame != int(time.monotonic() * 10) and self.app.session is not None:
                    self.draw()
                action = self._pending.popleft() if self._pending else self.screen.read_key(timeout=0.1)
                if action == "eof":
                    if self.app.editor.value:
                        continue
                    break
                if action == "idle":
                    if self._quit_armed and time.monotonic() - self._quit_armed >= 1.5:
                        self._quit_armed = 0.0
                        self.dirty = True
                    continue
                self.handle(action)
                self.dirty = True
        finally:
            self.loader.stop()
            self._leave()
            self.stream.write("\r\n")
            self.screen.exit()
        return 0

    def _take_status(self) -> None:
        ready = self.loader.drain()
        status = ready.get("status") if ready else None
        data = status.get("data") if isinstance(status, dict) else None
        items = data.get("items") if isinstance(data, dict) else None
        if isinstance(items, dict) and items.get("llm_model"):
            self.app.model = str(items["llm_model"])
            self.dirty = True

    def during_turn(self) -> None:
        """Called while a turn runs: stop keys stop it; typing goes on in the prompt."""
        action = self.screen.read_key(timeout=0)
        if action in ("interrupt", "escape"):
            turn = self.app.session.current_turn if self.app.session else ""
            if turn and self.app.client.cancel(turn):
                self.app.state = "cancelling"
        elif action == "enter":
            self._pending.append("enter")          # sent when this answer is done
        elif action not in ("idle", "eof"):
            self._edit(action)
        if self.dirty or self._frame != int(time.monotonic() * 10):
            self.draw()

    # -- keys ----------------------------------------------------------------------

    def handle(self, action: str) -> None:
        if self.modal is not None:
            answer = self.modal.handle(action)
            if answer is not None:
                self._answer = answer
                self.modal = None
            return
        editor = self.app.editor
        if action == "enter":
            if self.completion:
                editor.set(self.completion[self.completion_index])
                self.completion = []
            line = editor.take()
            if line.strip():
                self.app.transcript.append("user", line)
                self.draw()
                self.app.handle(line)
                self.loader.request("status", force=True)
            return
        if action == "interrupt":
            if self.completion:
                self.completion = []
            elif editor.value:
                editor.value, editor.cursor = "", 0
                editor.pastes = {}
            elif time.monotonic() - self._quit_armed < 1.5:
                self.app.stop = True
            else:
                self._quit_armed = time.monotonic()
            return
        if action == "control:p":                 # the commands, as a menu
            editor.set("/")
            self._menu()
            return
        self._edit(action)

    def _edit(self, action: str) -> None:
        editor = self.app.editor
        if self.completion and action in ("up", "down"):
            n = len(self.completion)
            self.completion_index = (self.completion_index + (1 if action == "down" else -1)) % n
            return
        if action in ("tab", "complete"):
            if self.completion:
                editor.set(self.completion[self.completion_index] + " ")
                self.completion = []
            else:
                matches = editor.complete_next()
                self.completion = matches if len(matches) > 1 else []
                self.completion_index = max(0, editor.match_index)
            return
        if action == "escape":
            self.completion = []
            return
        if action.startswith("text:"):
            editor.insert(action[5:])
        elif action.startswith("paste:"):
            editor.paste(action[6:])
        elif action == "backspace":
            editor.backspace()
        elif action in ("left", "right", "home", "end"):
            editor.move(action)
        elif action in ("up", "down"):
            editor.recall(action)
        else:
            return
        self._menu()

    def _menu(self) -> None:
        """Typing a /command shows the commands that match, as other agents do."""
        value = self.app.editor.value
        if value.startswith("/") and " " not in value:
            self.completion = commands.completions(value) or []
            self.completion_index = 0
        else:
            self.completion = []

    # -- prompts the engine or a command asks for -------------------------------------

    def _ask_modal(self, overlay):
        self.modal = overlay
        self._answer = None
        while self._answer is None and self.modal is not None:
            if self.app.session is not None:
                self._take_status()
            self.draw()
            action = self.screen.read_key(timeout=0.1)
            if action == "idle":
                continue
            if action == "eof":
                self.modal, self._answer = None, ""
                break
            self.handle(action)
        answer, self._answer = self._answer, None
        self.dirty = True
        return answer

    def show_approval(self, event: dict) -> str:
        answer = self._ask_modal(modal.ApprovalModal(event))
        return str(answer or "")

    def confirm(self, prompt: str) -> bool:
        return bool(self._ask_modal(modal.ConfirmModal(prompt)))

    def secret(self, prompt: str) -> str:
        answer = self._ask_modal(modal.SecretModal(prompt))
        return answer if isinstance(answer, str) else ""
