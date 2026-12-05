"""Style and reflow conversation blocks for the terminal canvas."""

from __future__ import annotations

import re
from functools import lru_cache
from itertools import groupby

from shani_chronoa.tui.canvas import sanitize
from shani_chronoa.tui.layout import cell_width, clip, columns

_INLINE = re.compile(r"`([^`]+)`|\*\*([^*]+)\*\*|(?<!\w)\*([^*]+)\*")
_FENCE = re.compile(r"^\s*```\s*([\w+.-]*)\s*$")
_HEADING = re.compile(r"^\s*#{1,6}\s+(.+)$")
_LIST = re.compile(r"^\s*([-+*]|\d+[.)])\s+(.+)$")
_LABELS = {
    "user": ("You", "accent"),
    "reply": ("Chronoa", "bold"),
    "tool": ("Tool", "accent"),
    "success": ("Done", "success"),
    "notice": ("Notice", "dim"),
    "error": ("Error", "error"),
    "approval": ("Approval", "warning"),
    "selection": ("Choose", "warning"),
}


def _inline(text: str, style: str) -> list[tuple[str, str]]:
    spans = []
    start = 0
    for match in _INLINE.finditer(text):
        spans.append((text[start : match.start()], style))
        spans.append(
            (
                match.group(match.lastindex),
                ("code", "bold", "italic")[match.lastindex - 1],
            )
        )
        start = match.end()
    spans.append((text[start:], style))
    return spans


def _wrap(spans, width, *, prefix="", indent="", preserve=False):
    """Wrap styled text in display columns and keep code whitespace intact."""
    chars = [(char, style) for text, style in spans for char in text]
    style = spans[0][1] if spans else ""
    if not chars:
        yield ((prefix, style),)
        return
    start = 0
    while start < len(chars):
        prefix = clip(prefix, width - 2)
        budget = width - columns(prefix)
        end, used, last_space = start, 0, start
        while end < len(chars):
            char = chars[end][0]
            if used + cell_width(char) > budget:
                break
            if char.isspace():
                last_space = end
            used += cell_width(char)
            end += 1
        if (
            not preserve
            and end < len(chars)
            and not chars[end][0].isspace()
            and last_space > start
        ):
            end = last_space
        content = (
            ("".join(char for char, _ in group), span_style)
            for span_style, group in groupby(chars[start:end], key=lambda cell: cell[1])
        )
        yield ((prefix, style), *content)
        start = end
        while not preserve and start < len(chars) and chars[start][0].isspace():
            start += 1
        prefix = indent


def render(kind: str, text: str, width: int):
    """Yield styled rows for a transcript block at the current pane width."""
    width = max(2, width)
    label, style = _LABELS.get(kind, ("", "dim" if kind == "intro" else ""))
    if kind in ("user", "reply"):
        yield ((label, style),)
    prefix = f"{label} · " if label and kind not in ("user", "reply") else ""
    fenced = False
    for source in text.split("\n"):
        line = sanitize(source.expandtabs(4))
        if kind != "reply":
            # Printed command results (no kind) already carry their own
            # indentation, so they wrap by character; what a person typed and
            # the intro wrap by word ("Ctrl" / "+P." split a key name).
            yield from _wrap([(line, style)], width, prefix=prefix, preserve=not prefix and kind == "")
            prefix = ""
            continue
        fence = _FENCE.match(line)
        if fence:
            if not fenced:
                yield ((clip("┌ " + (fence[1] or "Code"), width), "code"),)
            else:
                yield (("└" + "─" * (width - 1), "code"),)
            fenced = not fenced
        elif fenced:
            yield from _wrap(
                [(line, "code")], width, prefix="│ ", indent="│ ", preserve=True
            )
        elif heading := _HEADING.match(line):
            yield from _wrap(_inline(heading[1], "bold"), width)
        elif item := _LIST.match(line):
            bullet = item[1] if item[1][0].isdigit() else "•"
            yield from _wrap(
                _inline(item[2], ""),
                width,
                prefix=bullet + " ",
                indent=" " * (len(bullet) + 1),
            )
        elif line.lstrip().startswith("> "):
            yield from _wrap(
                _inline(line.lstrip()[2:], "dim"), width, prefix="│ ", indent="│ "
            )
        else:
            yield from _wrap(_inline(line, ""), width)


@lru_cache(maxsize=256)
def rows(kind: str, text: str, width: int):
    """Cache committed blocks. The live reply uses render() directly."""
    return tuple(render(kind, text, width))
