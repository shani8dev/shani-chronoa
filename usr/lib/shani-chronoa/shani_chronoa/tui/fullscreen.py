"""Full-screen terminal view for the Chronoa client.

Standard library only: ANSI escapes for the alternate screen, termios for raw
keys, and os.read for input. The engine still decides everything; this module
only lays out what the Agent already said and sends the person's line back.

No stateful UI framework and no second copy of a command table: the editor
asks `tui.commands` for completions, and the session in `tui.app` handles the
line exactly as it does in the simple REPL.
"""

from __future__ import annotations

import os
import select
import sys
import termios
import tty
from typing import List, Optional, TextIO

PROMPT = "chronoa> "
_HINT = "Enter send · Tab complete · ↑↓ history · PgUp/PgDn scroll · Ctrl+C cancel · Ctrl+D quit"


class Screen:
    """A tiny alternate-screen writer with a raw-mode input file descriptor."""

    def __init__(
        self, stream: Optional[TextIO] = None, fd: Optional[int] = None
    ) -> None:
        self._stream = stream if stream is not None else sys.stdout
        self._fd = fd if fd is not None else sys.stdin.fileno()
        self._saved = None
        self._in_alternate = False
        self._next_byte = b""

    @property
    def isatty(self) -> bool:
        return bool(getattr(self._stream, "isatty", lambda: False)())

    def enter(self) -> None:
        if not self.isatty:
            return
        self._saved = termios.tcgetattr(self._fd)
        tty.setraw(self._fd)
        # bracketed paste: a pasted block arrives as one, so its newlines are
        # not each an Enter that sends a line of it
        self._stream.write("\x1b[?1049h\x1b[?2004h\x1b[?25l\x1b[2J\x1b[H")
        self._stream.flush()
        self._in_alternate = True

    def exit(self) -> None:
        if not self._in_alternate:
            return
        if self._saved is not None:
            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._saved)
        self._stream.write("\x1b[?2004l\x1b[?25h\x1b[?1049l")
        self._stream.flush()
        self._in_alternate = False

    def _read_paste(self) -> str:
        """The pasted text up to the terminal's end mark (ESC [ 201 ~)."""
        data = b""
        end = b"\x1b[201~"
        while not data.endswith(end):
            if not select.select([self._fd], [], [], 1.0)[0]:
                break                      # no end mark: take what came
            data += os.read(self._fd, 65536)
        if data.endswith(end):
            data = data[: -len(end)]
        return data.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")

    def size(self) -> tuple:
        try:
            size = os.get_terminal_size(self._fd)
            return max(20, size.columns), max(6, size.lines)
        except OSError:
            return 80, 24

    def draw(
        self,
        header: List[str],
        body: List[str],
        input_line: str,
        cursor: int,
        scroll: int,
    ) -> None:
        """One atomic repaint; `scroll` counts lines held above the viewport."""
        if not self._in_alternate:
            return
        width, height = self.size()
        available = max(1, height - len(header) - 3)
        shown = (
            body[-available:]
            if not scroll
            else body[
                max(0, len(body) - available - scroll) : len(body) - scroll or None
            ]
        )
        out = ["\x1b[H\x1b[J"]
        for line in header:
            out.append(line[:width] + "\n")
        out.append("─" * width + "\n")
        for line in shown:
            out.append(line[:width].rstrip() + "\n")
        out.append("─" * width + "\n")
        out.append(PROMPT + input_line[: width - len(PROMPT)])
        out.append("\x1b[?25h")
        out.append(
            f"\x1b[{height};{len(PROMPT) + min(cursor, width - len(PROMPT)) + 1}H"
        )
        self._stream.write("".join(out))
        self._stream.flush()

    def commit(self, canvas, *, cursor=None, visible=True, force_rows=()):
        """Differential paint from `tui.canvas`; the legacy `draw` stays intact."""
        if not self._in_alternate:
            return canvas
        painted = canvas.commit(
            self._stream,
            getattr(self, "_previous", None),
            cursor=cursor,
            visible=visible,
            force_rows=force_rows,
        )
        self._previous = painted
        return painted

    def on_resize(self) -> None:
        """Forget the painted frame so the next commit redraws every row."""
        self._previous = None

    def read_key(self, timeout=None) -> str:
        """One key, or `"idle"` when nothing arrived within `timeout`.

        The multi-pane view polls with a short timeout so background panel
        results can be drawn without waiting for a keystroke. The legacy
        caller keeps the blocking default.
        """
        if self._next_byte:
            first, self._next_byte = self._next_byte, b""
        else:
            if (
                timeout is not None
                and not select.select([self._fd], [], [], timeout)[0]
            ):
                return "idle"
            first = os.read(self._fd, 1)
        if not first:
            return "eof"
        if first in (b"\r", b"\n"):
            return "enter"
        if first == b"\x03":
            return "interrupt"
        if first == b"\x04":
            return "eof"
        if first == b"\x7f":
            return "backspace"
        if first == b"\t":
            return "tab"
        if first == b"\x00":  # Ctrl+Space: complete without moving pane focus
            return "complete"
        if first == b"\x1b":
            if not select.select([self._fd], [], [], 0.05)[0]:
                return "escape"
            second = os.read(self._fd, 1)
            if second != b"[":
                self._next_byte = second
                return "escape"
            third = os.read(self._fd, 1)
            if third == b"Z":
                return "shift_tab"
            if third == b"2":
                seq = third
                while not seq.endswith(b"~") and len(seq) < 6 and select.select([self._fd], [], [], 0.05)[0]:
                    seq += os.read(self._fd, 1)
                if seq == b"200~":
                    return "paste:" + self._read_paste()
                return "escape"
            if third in (b"5", b"6") and select.select([self._fd], [], [], 0.01)[0]:
                os.read(self._fd, 1)  # the trailing '~' of PgUp/PgDn
            return {
                b"A": "up",
                b"B": "down",
                b"C": "right",
                b"D": "left",
                b"H": "home",
                b"F": "end",
                b"5": "pageup",
                b"6": "pagedown",
            }.get(third, "escape")
        if first == b"\x02":  # Ctrl+B: the sidebar shown or hidden
            return "control:b"
        if first == b"\x10":  # Ctrl+P: the palette
            return "control:p"
        if first == b"\x0f":  # Ctrl+O: the detail pane
            return "control:o"
        if first == b"\x12":  # Ctrl+R: refresh panels
            return "control:r"
        if first[0] < 32:
            return "control"
        # The leading byte announces a UTF-8 character's width; read the rest
        # without blocking so a Latin key never waits for more input.
        width = (
            1
            if first[0] < 0x80
            else 2
            if first[0] >> 5 == 6
            else 3
            if first[0] >> 4 == 14
            else 4
            if first[0] >> 3 == 30
            else 1
        )
        raw = bytearray(first)
        for _ in range(width - 1):
            if select.select([self._fd], [], [], 0.01)[0]:
                raw += os.read(self._fd, 1)
        return "text:" + raw.decode("utf-8", "replace")


class LineEditor:
    """The input line: insert, move, history and one-token completion."""

    def __init__(self, history: Optional[List[str]] = None) -> None:
        self.value = ""
        self.cursor = 0
        self.history: List[str] = list(history or [])
        self._index = len(self.history)  # first Up recalls the newest line
        self.matches: List[str] = []
        self.match_index = 0
        self._match_start = self._match_end = 0
        self.pastes: dict = {}       # "[paste #n +k lines]" -> the text it stands for

    def paste(self, text: str) -> None:
        """A paste: short single lines as typed; a block or a long one as a
        placeholder the line can hold, sent in full (`take`)."""
        text = str(text)
        if "\n" not in text.strip("\n") and len(text) <= 1000:
            self.insert(text.strip("\n"))
            return
        lines = text.strip("\n").count("\n") + 1
        token = f"[paste #{len(self.pastes) + 1} +{lines} lines]"
        self.pastes[token] = text.strip("\n")
        self.insert(token)

    def insert(self, chars: str) -> None:
        self.matches = []
        self.value = self.value[: self.cursor] + chars + self.value[self.cursor :]
        self.cursor += len(chars)

    def backspace(self) -> None:
        self.matches = []
        if self.cursor:
            self.cursor -= 1
            self.value = self.value[: self.cursor] + self.value[self.cursor + 1 :]

    def move(self, action: str) -> None:
        self.matches = []
        if action == "left":
            self.cursor = max(0, self.cursor - 1)
        elif action == "right":
            self.cursor = min(len(self.value), self.cursor + 1)
        elif action == "home":
            self.cursor = 0
        elif action == "end":
            self.cursor = len(self.value)

    def recall(self, action: str) -> None:
        if not self.history:
            return
        self._index = max(
            0, min(len(self.history), self._index + (-1 if action == "up" else 1))
        )
        self.set(self.history[self._index] if self._index < len(self.history) else "")

    def take(self) -> str:
        line = self.value
        if line.strip():
            self.history.append(line)
        self._index = len(self.history)
        for token, text in self.pastes.items():
            line = line.replace(token, text)
        self.pastes = {}
        self.set("")
        return line

    def complete(self) -> List[str]:
        """Replace the current token with the common completion; return matches."""
        from shani_chronoa.tui import commands

        left = self.value[: self.cursor]
        token_start = max(left.rfind(" "), left.rfind("\t")) + 1
        token = left[token_start:]
        if token.startswith("@"):
            matches = commands.path_completions(token)
            token_start += 1
        elif left.lstrip().startswith("/"):
            token_start = len(left) - len(left.lstrip())
            matches = commands.completions(left[token_start:])
        else:
            return []
        if not matches:
            return []
        self._match_start = token_start
        tail = self.value[self.cursor :]
        self._match_end = (
            self.cursor + len(tail.split(maxsplit=1)[0])
            if tail and not tail[0].isspace()
            else self.cursor
        )
        self._fill(os.path.commonprefix(matches), complete=len(matches) == 1)
        self.matches = matches if len(matches) > 1 else []
        self.match_index = -1
        return matches

    def _fill(self, text: str, *, complete: bool) -> None:
        suffix = self.value[self._match_end :]
        if complete and not text.endswith(("/", " ")) and not suffix:
            text += " "
        self.value = self.value[: self._match_start] + text + suffix
        self.cursor = self._match_end = self._match_start + len(text)

    def set(self, value: str) -> None:
        """Prefill the input line from a sidebar row or the palette."""
        self.value = str(value)
        self.cursor = len(self.value)
        self.matches = []
        self.match_index = 0

    def complete_next(self) -> "list[str]":
        """Cycle a completion popup instead of committing its common prefix."""
        if not self.matches:
            return self.complete()
        self.match_index = (self.match_index + 1) % len(self.matches)
        self._fill(self.matches[self.match_index], complete=True)
        return self.matches


class Transcript:
    """Command output and typed conversation blocks for the full-screen view."""

    def __init__(self, app) -> None:
        self.app = app
        self.lines: List[str] = []
        self.kinds: dict[int, str] = {}
        self.reply = ""
        self._partial = ""

    def append(self, kind: str, text: str) -> None:
        self.kinds[len(self.lines)] = kind
        self.lines.append(text)

    def finish_reply(self) -> None:
        if self.reply:
            self.append("reply", self.reply)
            self.reply = ""

    def event(self, event: dict) -> None:
        kind = event.get("event")
        text = str(event.get("text") or "")
        if kind == "reply":
            self.reply += text
        elif kind == "done":
            self.finish_reply()
        elif kind in ("tool", "tool_done", "error", "notice", "approval", "selection"):
            self.finish_reply()
            if kind == "tool_done":
                kind = "success" if event.get("ok") else "error"
                if kind == "success":
                    text = str(event.get("tool") or "Tool completed")
                else:
                    text = text or "Tool failed"
            if text:
                self.append(kind, text)

    def write(self, text: str) -> int:
        text = str(text)
        # The approval chooser prints its prompt in place with a leading
        # carriage return and no newline. In a full-screen view that line
        # must still be visible, and it is the readiness marker a script
        # (or the person) can wait for before answering.
        if "choice [" in text:
            self.lines.append(text.strip())
            self._partial = ""
            self.app.dirty = True
            if getattr(self.app, "screen", None) is not None and self.app.screen.isatty:
                self.app.draw()  # the chooser is waiting: show its prompt now
            return len(text)
        if text.strip("\r ") == "":
            return len(text)
        self._partial += text
        while "\n" in self._partial:
            line, self._partial = self._partial.split("\n", 1)
            self.lines.append(line.rstrip("\r"))
        if self.lines:
            self.app.dirty = True
        return len(text)

    def flush(self) -> None:
        if self._partial:
            self.lines.append(self._partial.rstrip("\r"))
            self._partial = ""
            self.app.dirty = True

    def isatty(self) -> bool:
        return False
