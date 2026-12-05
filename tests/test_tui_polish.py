"""The full-screen client's finish: pastes, Tab, approvals by number, room for the chat."""
import time

from shani_chronoa.tui import chat, layout, modal
from shani_chronoa.tui.fullscreen import LineEditor


def test_a_pasted_block_is_one_placeholder_sent_in_full():
    editor = LineEditor()
    editor.insert("look at this: ")
    editor.paste("first line\nsecond line\nthird line\n")
    assert editor.value == "look at this: [paste #1 +3 lines]"
    assert editor.take() == "look at this: first line\nsecond line\nthird line"
    assert editor.pastes == {}


def test_a_short_paste_is_typed_as_it_is():
    editor = LineEditor()
    editor.paste("hello world\n")
    assert editor.value == "hello world"
    assert editor.pastes == {}


def test_a_very_long_single_line_paste_is_kept_out_of_the_line():
    editor = LineEditor()
    editor.paste("x" * 1500)
    assert editor.value == "[paste #1 +1 lines]"
    assert editor.take() == "x" * 1500


def test_a_number_answers_an_approval_once_it_has_been_seen():
    m = modal.ApprovalModal({"text": "Run it?", "options": ["Allow this once", "Deny"]})
    m.opened = time.monotonic()                 # just opened: a typed-ahead digit only selects
    assert m.handle("text:2") is None and m.index == 1
    m.opened = time.monotonic() - modal.SETTLE - 0.1
    assert m.handle("text:2") == "Deny"


def test_an_approval_asks_for_only_the_rows_it_needs():
    m = modal.ApprovalModal({"text": "Run the command?", "detail": "line one\nline two",
                             "options": ["Allow this once", "Deny"]})
    assert m.wanted_height(80) == 3 + 2 + 1 + 2  # words, options, hint, frame


def test_the_chat_keeps_64_columns_before_the_sidebar_takes_any():
    assert layout.layout(80, 24)["sidebar"].w == 0
    assert layout.layout(80, 24)["chat"].w == 80
    assert layout.layout(88, 24)["sidebar"].w == 24
    assert layout.layout(80, 24, force_sidebar=True)["sidebar"].w == 24   # Ctrl+B
    assert layout.layout(120, 30, sidebar_w=0)["sidebar"].w == 0          # Ctrl+B, wide


def test_typed_words_wrap_by_word_and_printed_output_by_character():
    intro = [("".join(text for text, _ in row)) for row in chat.render(
        "intro", "Ask a question or open the command palette with Ctrl+P.", 54)]
    assert all("Ctrl+P." in row or "Ctrl" not in row for row in intro), intro
    table = [("".join(text for text, _ in row)) for row in chat.render("", "a" * 30, 10)]
    assert table[0] == "a" * 10                 # command output keeps its columns
