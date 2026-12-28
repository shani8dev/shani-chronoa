"""A panel's status row shows its error text as text (2026-12-28).

`Adw.ActionRow` reads title and subtitle as Pango markup unless told not to.
The desktop panel's row carries busctl's own error, which on a machine with no
session bus says "consider using --machine=<user>@.host"; as markup that is an
unclosed element, GTK rejects the whole string, and the row - the one meant to
explain what is wrong - showed nothing (CI log, test_models_panel_is_not_prebuilt).
"""
import os

import pytest

BUSCTL = ("Failed to set bus address: $DBUS_SESSION_BUS_ADDRESS and $XDG_RUNTIME_DIR "
          "not defined (consider using --machine=<user>@.host --user to connect to bus "
          "of other user) & more")


@pytest.mark.skipif(not any(os.environ.get(k) for k in ("DISPLAY", "WAYLAND_DISPLAY", "BROADWAY_DISPLAY")),
                    reason="libadwaita rows need a display")
def test_a_status_rows_detail_is_not_markup():
    from shani_chronoa.ui_gtk.gui.surfaces import common

    if not common.adw_ready():
        pytest.skip("libadwaita could not be initialised here")
    row = common.status_row(common.STATUS_UNKNOWN, "The desktop integration could not be read", BUSCTL)
    assert row.get_use_markup() is False, "error text is read as markup and a <tag> in it blanks the row"
    assert "--machine=<user>@.host" in row.get_subtitle()
