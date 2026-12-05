"""The full multi-pane Chronoa view: shell, not brain.

This module lays out panes, routes keys and paints frames. Every answer,
command, approval and consent decision still goes through the app's existing
`handle`/`ask`/`capability` code; the panes only read Inventory sections through
the bounded loader and prefill input lines. No engine import, no new D-Bus
method and no dependency beyond the standard library.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Optional

from shani_chronoa.tui import chat, commands, layout, modal, panels
from shani_chronoa.tui.canvas import Canvas, sanitize
from shani_chronoa.tui.fullscreen import PROMPT
from shani_chronoa.tui.loader import PanelLoader
from shani_chronoa.tui.palette import Palette

SECTIONS = ("status", "conversations", "skills", "capabilities", "models")
DETAIL_SECTIONS = (
    "status",
    "conversations",
    "skills",
    "capabilities",
    "models",
    "routines",
    "triggers",
    "privacy",
    "memory",
    "senses",
)
_SIDEBAR_COMMANDS = ("/conversations ", "/skills ", "/models ", "/status ")
_SIDEBAR_TITLES = ("CONVERSATIONS", "SKILLS", "MODELS", "STATUS")
_FOCUS = ("input", "sidebar", "detail")


class FullScreenView:
    """Panes, focus, overlays and one buffered frame per dirty state."""

    def __init__(self, app, screen, stream, *, color: bool = False) -> None:
        self.app = app
        self.screen = screen
        self.stream = stream
        self.color = color
        self.rects: dict = {}
        self.sidebar_hidden = False       # Ctrl+B: the conversation full width
        self.sidebar_forced = False       # Ctrl+B on a narrow terminal: shown anyway
        self._quit_armed = 0.0            # when an idle Ctrl+C asked for a second one
        self._busy_since = 0.0            # when the current turn started (the working line's seconds)
        self._busy_shown = -1
        self.focus = "input"
        self.scroll = 0
        self.detail_scroll = 0
        self.sidebar_index = 0
        self.detail_section = "status"
        self.detail_open = False
        self.loader = PanelLoader(app.client, SECTIONS)
        self.palette: Optional[Palette] = None
        self.palette_query = ""
        self.modal = None
        self.completion: list = []
        self.completion_index = 0
        self.dirty = True
        self._size = (0, 0)
        self._answer = None
        self._pending_keys: deque[str] = deque()

    # -- lifecycle --------------------------------------------------------

    def enter(self) -> None:
        self.screen.enter()
        self.loader.start()
        self.draw()

    def exit(self) -> None:
        self.loader.stop()
        self.screen.exit()

    def refresh_panels(self) -> None:
        for section in SECTIONS:
            self.loader.request(section, force=True)
        self.dirty = True

    def toggle_detail(self) -> None:
        self.detail_open = not self.detail_open
        self.focus = "detail" if self.detail_open else "input"
        if self.detail_open:
            self.loader.request(self.detail_section)
        self.dirty = True

    def open_palette(self) -> None:
        self.palette = Palette(commands.palette_commands())
        self.palette_query = ""
        self.palette.filter("")
        self.dirty = True

    # -- drawing ----------------------------------------------------------

    def draw(self) -> None:
        if not self.screen.isatty:
            return
        width, height = self.screen.size()
        if (width, height) != self._size:
            self._size = (width, height)
            self.screen.on_resize()
        rects = layout.layout(width, height, detail_open=self.detail_open,
                              sidebar_w=0 if self.sidebar_hidden else 24,
                              force_sidebar=self.sidebar_forced)
        self.rects = rects
        if self.focus == "sidebar" and not rects["sidebar"].w:
            self.focus = "input"
        canvas = Canvas(height, width, color=self.color)
        self._draw_header(canvas, rects["header"], width)
        self._draw_sidebar(canvas, rects["sidebar"])
        self._draw_chat(canvas, rects["chat"])
        if self.detail_open and rects["detail"].w:
            self._draw_detail(canvas, rects["detail"])
        input_rect = rects["input"]
        row, col = self._draw_input(canvas, input_rect)
        self._draw_footer(canvas, rects["footer"])
        if self.completion and self.focus == "input" and self.modal is None:
            self._draw_completion(canvas, input_rect)
        if self.palette is not None:
            margin = min(8, width // 6)
            self.palette.render(
                canvas,
                layout.Rect(margin, 1, width - 2 * margin, min(15, height - 3)),
                self.palette_query,
                self.palette.index,
            )
        if self.modal is not None:
            region = (
                layout.Rect(0, 1, width, height - 3)
                if height >= 9
                else layout.Rect(0, 0, width, height)
            )
            margin = max(0, (width - 86) // 2)
            box_x, box_w = margin, width - 2 * margin
            box_h = region.h
            chat = self.rects.get("chat") if isinstance(getattr(self, "rects", None), dict) else None
            if chat is not None and chat.w >= 30 and hasattr(self.modal, "wanted_height"):
                box_x, box_w = chat.x, chat.w      # inside the chat pane, over nothing else
            # an approval is sized to what it says and sits at the foot of the
            # chat: the conversation that led to it stays readable above
            if hasattr(self.modal, "wanted_height"):
                box_h = min(region.h, self.modal.wanted_height(box_w))
            self.modal.render(
                canvas, layout.Rect(box_x, region.y + region.h - box_h, box_w, box_h)
            )
        cursor = (
            (row, col)
            if self.focus == "input" and self.modal is None and self.palette is None
            else None
        )
        self.screen.commit(
            canvas,
            cursor=cursor,
            visible=cursor is not None,
            force_rows=(row, rects["footer"].y),
        )
        self.dirty = False

    def _draw_header(self, canvas, rect, width: int) -> None:
        brand = " Chronoa "
        state = sanitize(self.app.state)
        status = f" {state} · focus: {self.focus} "
        if layout.columns(brand + status) > width:
            status = " " + state
        status = layout.clip(status, width - len(brand))
        status_col = width - layout.columns(status)
        canvas.text(rect.y, rect.x, brand, "accent")
        model = layout.clip(" " + sanitize(self.app.model), status_col - len(brand))
        canvas.text(rect.y, rect.x + len(brand), model, "dim")
        canvas.text(
            rect.y, status_col, status, "success" if state == "ready" else "warning"
        )

    def _draw_input(self, canvas, rect):
        editor = self.app.editor
        before = sanitize(editor.value[: editor.cursor])
        after = sanitize(editor.value[editor.cursor :])
        width = rect.w - len(PROMPT)
        visible_cols = 0
        start = len(before)
        while start and visible_cols + layout.cell_width(before[start - 1]) < width:
            start -= 1
            visible_cols += layout.cell_width(before[start])
        tail = before[start:]
        canvas.text(rect.y, rect.x, PROMPT, "accent")
        if self.app.session and not self._busy_since:
            self._busy_since = time.monotonic()
        elif not self.app.session:
            self._busy_since = 0.0
        if not editor.value:
            secs = int(time.monotonic() - self._busy_since) if self._busy_since else 0
            self._busy_shown = secs
            hint = (
                f"Working… {secs}s · Esc to stop"
                if self.app.session
                else "Ask Chronoa or type /"
            )
            canvas.text(rect.y, rect.x + len(PROMPT), layout.clip(hint, width), "dim")
        else:
            canvas.text(rect.y, rect.x + len(PROMPT), layout.clip(tail + after, width))
        return rect.y, rect.x + len(PROMPT) + visible_cols

    def _draw_footer(self, canvas, rect) -> None:
        if self.palette is not None:
            hint = "↑↓ choose · Enter fill prompt · Esc close"
        elif self.focus == "sidebar":
            hint = "↑↓ select section · Enter fill prompt · Tab focus · Esc return"
        elif self.focus == "detail":
            hint = "←→ section · ↑↓ scroll · Ctrl+O close · Tab focus"
        elif self.app.session:
            hint = (
                "PgUp/PgDn scroll"
                if self.app.state == "cancelling"
                else "Esc or Ctrl+C stop · PgUp/PgDn scroll"
            )
        elif time.monotonic() - self._quit_armed < 1.5 and not self.app.editor.value:
            hint = "Press Ctrl+C again to quit (Ctrl+D quits too)"
        elif self.app.editor.value.startswith("/") or "@" in self.app.editor.value:
            hint = "Tab complete · Enter send · Ctrl+P palette"
        else:
            hint = "/help commands · Ctrl+P palette"
            if rect.w >= 55:
                hint += " · Ctrl+O details"
            if rect.w >= 84:
                hint = "/help commands · Ctrl+P palette · Ctrl+O details · @file attach · Tab focus · PgUp/PgDn scroll"
        canvas.text(rect.y, rect.x, layout.clip(hint, rect.w), "dim")

    def _draw_sidebar(self, canvas, rect) -> None:
        if not rect.w:
            return
        canvas.box(rect, "WORKSPACE", "accent" if self.focus == "sidebar" else "dim")
        lines = panels.sidebar_lines(self.loader, rect.w - 2)
        viewport = max(0, rect.h - 2)
        title = _SIDEBAR_TITLES[self.sidebar_index]
        start = (
            lines.index(title)
            if self.focus == "sidebar" and title in lines[viewport:]
            else 0
        )
        for offset, line in enumerate(lines[start : start + viewport]):
            selected = self.focus == "sidebar" and line == title
            style = (
                "selected" if selected else "accent" if line in _SIDEBAR_TITLES else ""
            )
            value = "› " + line if selected else line
            canvas.text(
                rect.y + 1 + offset, rect.x + 1, layout.clip(value, rect.w - 2), style
            )

    def _draw_chat(self, canvas, rect) -> None:
        viewport = max(1, rect.h - 2)
        width = max(2, rect.w - 4)
        transcript = self.app.transcript
        rows = []
        for index, block in enumerate(transcript.lines):
            kind = transcript.kinds.get(index, "")
            if kind in ("user", "reply") and rows:
                rows.append(())
            rows.extend(chat.rows(kind, block, width))
        if transcript.reply:
            if rows:
                rows.append(())
            rows.extend(chat.render("reply", transcript.reply, width))
        total = len(rows)
        self.scroll = layout.clamp_scroll(total, viewport, self.scroll)
        title = f"CHAT · {self.scroll} lines above latest" if self.scroll else "CHAT"
        canvas.box(rect, title, "accent" if self.focus == "input" else "dim")
        start = max(0, total - viewport - self.scroll)
        for offset, line in enumerate(rows[start : start + viewport]):
            col = rect.x + 2
            for text, style in line:
                canvas.text(rect.y + 1 + offset, col, text, style)
                col += layout.columns(text)

    def _draw_detail(self, canvas, rect) -> None:
        canvas.box(
            rect,
            self.detail_section.upper(),
            "accent" if self.focus == "detail" else "dim",
        )
        entry = self.loader.snapshot(self.detail_section)
        data = entry.get("data") if isinstance(entry, dict) else None
        if entry and entry.get("error"):
            data = {"error": entry["error"]}
        lines = panels.detail_lines(self.detail_section, data, rect.w - 2)
        if data is not None:
            lines = lines[1:]
        viewport = max(1, rect.h - 2)
        start = max(0, min(self.detail_scroll, max(0, len(lines) - viewport)))
        for offset, line in enumerate(lines[start : start + viewport]):
            canvas.text(rect.y + 1 + offset, rect.x + 1, line)

    def _draw_completion(self, canvas, input_rect) -> None:
        height = min(5, len(self.completion), max(0, input_rect.y - 2))
        top = max(1, input_rect.y - height - 1)
        start = max(0, self.completion_index - height + 1)
        for offset, match in enumerate(self.completion[start : start + height]):
            index = start + offset
            marker = "›" if index == self.completion_index else " "
            value = layout.clip(f"{marker} {match}", input_rect.w)
            canvas.text(
                top + offset,
                input_rect.x,
                value,
                "selected" if index == self.completion_index else "accent",
            )

    # -- key routing ------------------------------------------------------

    def run(self) -> int:
        self.enter()
        try:
            while not self.app.stop:
                ready = self.loader.drain()
                if ready:
                    status = ready.get("status")
                    data = status.get("data") if isinstance(status, dict) else None
                    items = data.get("items") if isinstance(data, dict) else None
                    if isinstance(items, dict) and items.get("llm_model"):
                        self.app.model = str(items["llm_model"])
                    self.dirty = True
                if self.dirty or self.screen.size() != self._size:
                    self.draw()
                action = (
                    self._pending_keys.popleft()
                    if self._pending_keys
                    else self.screen.read_key(timeout=0.1)
                )
                if action == "eof":
                    break
                if action == "idle":
                    # the "press Ctrl+C again" hint goes when its moment has passed
                    if self._quit_armed and time.monotonic() - self._quit_armed >= 1.5:
                        self._quit_armed = 0.0
                        self.dirty = True
                    continue
                self.handle(action)
        finally:
            self.exit()
        return 0

    def during_turn(self) -> None:
        action = self.screen.read_key(timeout=0)
        # the working line counts seconds
        if int(time.monotonic() - self._busy_since) != self._busy_shown:
            self.dirty = True
        if action in ("interrupt", "escape"):     # Esc stops it too, as in other terminals' agents
            turn = self.app.session.current_turn
            if turn and self.app.client.cancel(turn):
                self.app.state = "cancelling"
                self.dirty = True
        elif action in ("pageup", "pagedown"):
            self.scroll = max(0, self.scroll + (10 if action == "pageup" else -10))
            self.dirty = True
        elif action != "idle" and (
            action != "eof" or not self._pending_keys or self._pending_keys[-1] != "eof"
        ):
            self._pending_keys.append(action)
        if self.dirty or self.screen.size() != self._size:
            self.draw()

    def handle(self, action: str) -> None:
        if self.modal is not None:
            answer = self.modal.handle(action)
            if answer is not None:
                self._answer = answer
                self.modal = None
            self.dirty = True
            return
        if self.palette is not None:
            self._handle_palette(action)
            return
        # Tab completes on the prompt when there is something to complete (a
        # /command or an @file); with nothing to complete it moves the focus,
        # as before. Typing "/mo" Tab used to jump to the sidebar, and what came
        # next went there instead of the prompt.
        if action == "tab" and self.focus == "input" and self._completable():
            action = "complete"
        if action in ("tab", "shift_tab"):
            delta = 1 if action == "tab" else -1
            focusable = _FOCUS if self.rects["sidebar"].w else ("input", "detail")
            self.focus = focusable[
                (focusable.index(self.focus) + delta) % len(focusable)
            ]
            if self.focus == "detail":
                if delta == -1 and not self.detail_open:
                    self.focus = focusable[-2]
                else:
                    self.detail_open = True
                    self.loader.request(self.detail_section)
            elif self._size[0] < 100:
                self.detail_open = False
            self.dirty = True
            return
        if action == "control:p":
            self.open_palette()
            return
        if action == "control:b":
            # wide: shown by default, Ctrl+B hides it; narrow: hidden, Ctrl+B shows it
            if self._size[0] < 88:
                self.sidebar_forced = not self.sidebar_forced
                self.sidebar_hidden = False
            else:
                self.sidebar_hidden = not self.sidebar_hidden
            if self.sidebar_hidden and self.focus == "sidebar":
                self.focus = "input"
            self.dirty = True
            return
        if action == "control:o":
            self.toggle_detail()
            return
        if action == "control:r":
            self.refresh_panels()
            return
        if self.focus == "sidebar":
            self._handle_sidebar(action)
        elif self.focus == "detail":
            self._handle_detail(action)
        else:
            self._handle_input(action)
        self.dirty = True

    def _handle_palette(self, action: str) -> None:
        if action.startswith("text:"):
            self.palette_query += action[5:]
            self.palette.filter(self.palette_query)
        elif action == "backspace":
            self.palette_query = self.palette_query[:-1]
            self.palette.filter(self.palette_query)
        elif action in ("up", "down"):
            self.palette.move(-1 if action == "up" else 1)
        elif action == "enter":
            selected = self.palette.selected()
            if selected:
                self.app.editor.set("/" + selected.lstrip("/") + " ")
            self.palette = None
            self.focus = "input"
        elif action in ("escape", "interrupt"):
            self.palette = None
        self.dirty = True

    def _handle_sidebar(self, action: str) -> None:
        offsets = {"up": -1, "down": 1, "pageup": -5, "pagedown": 5}
        if action in offsets:
            self.sidebar_index = min(
                len(_SIDEBAR_COMMANDS) - 1, max(0, self.sidebar_index + offsets[action])
            )
        elif action == "enter":
            self.app.editor.set(_SIDEBAR_COMMANDS[self.sidebar_index])
            self.focus = "input"
        elif action == "escape":
            self.focus = "input"

    def _handle_detail(self, action: str) -> None:
        if action in ("left", "right"):
            index = DETAIL_SECTIONS.index(self.detail_section)
            self.detail_section = DETAIL_SECTIONS[
                (index + (-1 if action == "left" else 1)) % len(DETAIL_SECTIONS)
            ]
            self.detail_scroll = 0
            self.loader.request(self.detail_section)
        elif action in ("up", "down"):
            self.detail_scroll = max(
                0, self.detail_scroll + (-1 if action == "up" else 1)
            )
        elif action in ("pageup", "pagedown"):
            self.detail_scroll = max(
                0, self.detail_scroll + (-10 if action == "pageup" else 10)
            )
        elif action == "escape":
            self.focus = "input"
            if self._size[0] < 100:
                self.detail_open = False

    def _completable(self) -> bool:
        editor = self.app.editor
        left = editor.value[: editor.cursor]
        token = left[max(left.rfind(" "), left.rfind("\t")) + 1 :]
        return left.lstrip().startswith("/") or token.startswith("@")

    def _handle_input(self, action: str) -> None:
        editor = self.app.editor
        if action == "enter":
            line = editor.take()
            self.completion = []
            if line.strip():
                self.app.transcript.append("user", line)
                self.scroll = 0
                self.app.handle(line)
        elif action == "interrupt":
            turn = self.app.session.current_turn if self.app.session else ""
            if turn and self.app.client.cancel(turn):
                self.app.transcript.append("notice", "Turn cancelled.")
            elif editor.value:
                editor.value, editor.cursor = "", 0
                editor.pastes = {}
            elif time.monotonic() - self._quit_armed < 1.5:
                self.app.stop = True             # a second Ctrl+C on an empty prompt
            else:
                self._quit_armed = time.monotonic()   # the footer says to press again
        elif action == "backspace":
            self.completion = []
            editor.backspace()
        elif action.startswith("text:"):
            self.completion = []
            editor.insert(action[5:])
        elif action.startswith("paste:"):
            self.completion = []
            editor.paste(action[6:])
        elif action in ("left", "right", "home", "end"):
            self.completion = []
            editor.move(action)
        elif action in ("up", "down"):
            self.completion = []
            editor.recall(action)
        elif action in ("pageup", "pagedown"):
            self.scroll = max(0, self.scroll + (10 if action == "pageup" else -10))
        elif action == "complete":
            matches = editor.complete_next()
            self.completion = matches if len(matches) > 1 else []
            self.completion_index = max(0, editor.match_index)
        elif action == "escape":
            self.completion = []
        elif action == "control":
            pass

    # -- exclusive overlays -----------------------------------------------

    def _run_modal(self, overlay) -> object:
        self.modal = overlay
        self._answer = None
        self.dirty = True
        while self._answer is None and not self.app.stop:
            if self.dirty or self.screen.size() != self._size:
                self.draw()
            action = self.screen.read_key(timeout=0.1)
            if action == "eof":
                self._answer = ""
                break
            if action == "idle":
                continue
            answer = overlay.handle(action)
            if answer is not None:
                self._answer = answer
            self.dirty = True
        self.modal = None
        self.dirty = True
        return self._answer

    def show_approval(self, event: dict) -> str:
        answer = self._run_modal(modal.ApprovalModal(event))
        return str(answer or "")

    def confirm(self, prompt: str) -> bool:
        return bool(self._run_modal(modal.ConfirmModal(prompt)))

    def secret(self, prompt: str) -> str:
        return str(self._run_modal(modal.SecretModal(prompt)) or "")
