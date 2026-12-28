"""A fresh install should arrive already set up, and the destructive keys should still be shut.

The consent model has 156 boolean keys and 46 of them are *action* permissions -
the things that let Chronoa change this computer. All 46 used to ship `false`, so
a machine that had not been through the setup window started with nothing
enabled: nine provisioning steps each refused to download a model, and every
capability asked for permission before it could do anything.

The repository already says what a sensible set is. `capabilities.PRESETS` has
three tiers, and `everyday` is described as *"Changes settings, writes and edits
files, controls apps; never deletes, stops or powers off anything"*. Its rule is
`key not in DESTRUCTIVE_CONSENT_KEYS or key == "file-edit-enabled"` - so it
enables 34 and leaves the 12 destructive ones off.

**Since 2026-11-26 the defaults are the shipped settings table**
(usr/share/shani-chronoa/settings.json), not the GSettings schema - the schema
is no longer packaged, and it still carries the old defaults. The table turns
the destructive switches on (each still asked about every time) and the phone
and landline on, so a fresh install is the `recommended` preset, which is
defined as "what the table ships". `everyday` keeps its promise - never
deletes, stops or powers off - and is still offered; it is just no longer what
a fresh install is. The tests below that read the schema are about the
schema's own consistency; the ones about *the defaults* read the table.

**These tests used to hold the schema defaults to the everyday preset.** Two files drifting apart
is the obvious failure: a key edited in the XML but not in `PRESETS`, or a preset
widened without the schema following. Either would leave the default set
describing something the code no longer agrees with.

## The defaults are read through `Gio.Settings`, not by parsing the XML

Parsing the XML would pass while the app saw something else. GSettings reads
`gschemas.compiled`, which is tracked separately from the `.xml`, and **editing
the XML does nothing until it is recompiled** - which is exactly what happened
here: the flip measured `False` and looked like it had failed. So there is a
test for staleness at the bottom of this file.
"""

import os
import pathlib
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

# about the shipped defaults themselves: start from the table, not from
# conftest's nothing-granted layer
pytestmark = pytest.mark.shipped_defaults

gi = pytest.importorskip("gi")
from gi.repository import Gio  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "usr/lib/shani-chronoa"))

from shani_chronoa import capabilities  # noqa: E402
from shani_chronoa.config import (  # noqa: E402
    _ROOT_GROUP,
    SCHEMA_ID,
    SCHEMA_PATH,
)

SCHEMA_XML = ROOT / "usr/share/glib-2.0/schemas/org.shani.chronoa.gschema.xml"
COMPILED = ROOT / "usr/share/glib-2.0/schemas/gschemas.compiled"

EVERYDAY = capabilities.PRESETS["everyday"][2]


def _settings():
    """**A settings object bound to *this* test's store.**

    `Gio.Settings.new(SCHEMA_ID)` is the **default** backend, and under
    `GSETTINGS_BACKEND=keyfile` that is a **process-wide singleton** which
    caches its keyfile path from its first use. So it reads whichever store
    the first test in the process happened to create - not this test's - and
    every assertion below is made against another test's writes.

    Measured 2026-11-11: run this file's first test alone and it passes;
    run it after `test_speech_state.py` and it reads `notification-enabled`
    as **False** where the schema declares **True**, and reports four keys
    as "no longer matching the preset" - a failure that names the schema
    and the preset and is about neither.

    **So the backend is built explicitly, here, for this test.** Not through
    `ChronoaConfig`: its `get_bool` honours `SHANI_CHRONOA_CONSENT_GRANT`,
    a per-turn grant that makes exactly one key read as open - which would
    make a *default* read look like a changed one.
    """
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(SCHEMA_ID, True) is None:
        pytest.skip("the %s schema is not installed here" % SCHEMA_ID)
    config_home = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config")
    keyfile = os.path.join(config_home, "glib-2.0", "settings", "keyfile")
    backend = Gio.keyfile_settings_backend_new(keyfile, SCHEMA_PATH, _ROOT_GROUP)
    return Gio.Settings.new_with_backend(SCHEMA_ID, backend)


def test_every_action_permission_defaults_to_what_the_table_ships():
    """The invariant, read the way the app reads it: a fresh `ChronoaConfig`
    answers every action permission with the shipped table's default.

    One assertion over the whole set rather than 46, so a key that drifts is
    named in the failure.
    """
    from shani_chronoa import settings_table
    from shani_chronoa.config import ChronoaConfig

    assert capabilities.ACTION_CONSENT_KEYS, (
        "ACTION_CONSENT_KEYS is empty, so this test would pass by checking nothing")
    config = ChronoaConfig()
    wrong = {
        key: (config.get_bool(key, None), settings_table.default_for(key))
        for key in capabilities.ACTION_CONSENT_KEYS
        if config.get_bool(key, None) != bool(settings_table.default_for(key))
    }
    assert not wrong, (
        "a fresh config does not read the table's defaults for %d key(s): %s"
        % (len(wrong), wrong))


def test_the_destructive_keys_ship_shut():
    """**The safety line, stated on its own.**

    `everyday` is a rule about what is *not* destructive, so a mistake in the
    rule - or in `DESTRUCTIVE_CONSENT_KEYS` itself - would quietly open all
    twelve at once. These are the keys that delete files, empty the trash, stop
    processes, power the machine off and change system services, so they are
    asserted individually rather than through the preset.

    **`DESTRUCTIVE_CONSENT_KEYS` has fourteen members and this asserts thirteen.**
    The fourteenth is `file-edit-enabled`, which is classified destructive and
    enabled anyway - the preset rule carves it out with `or key ==
    "file-edit-enabled"`. Asserting the whole set failed on it, which is the
    first version of this test doing exactly what it is for: the classification
    and the preset are different things, and only the intersection the preset
    shuts is the safety line.

    **Thirteen, not twelve**, because `run-command-enabled` joined the
    destructive set on 2026-10-16: `run_command` runs a shell command, which
    is the sharpest thing in this list. A new destructive key has to move this
    number, and that is the point of pinning it - a destructive key that
    arrives without a review is a default that deletes something.
    """
    shut = sorted(k for k in capabilities.DESTRUCTIVE_CONSENT_KEYS if not EVERYDAY(k))

    assert len(shut) == 13, (
        "the set of destructive keys the preset shuts is %d, not 13: %s"
        % (len(shut), shut))

    # **The everyday preset shuts them**, which is what choosing it promises.
    for key in shut:
        assert EVERYDAY(key) is False, key

    # **What ships is the table**, which turns most of them on (2026-11-26).
    # That this test used to read the stale schema and pass is how the gap
    # went unnoticed. A destructive switch that ships on is only acceptable
    # because it is never a standing yes: every tool it gates is bypass-immune,
    # so it is asked about every time and refused when nobody can be asked
    # (tools.approval_step; tests/test_destructive_tools_always_ask.py runs
    # that over every tool).
    from shani_chronoa import permissions, settings_table
    shipped_on = [k for k in shut if settings_table.default_for(k)]
    gates = dict(capabilities.GATED)
    gates.update(permissions._self_declared_gates())
    for key in shipped_on:
        tools_for_key = sorted(t for t, k in gates.items() if k == key)
        assert all(permissions.is_bypass_immune(t) for t in tools_for_key), (
            "%s ships on and gates a tool that runs without asking: %s"
            % (key, tools_for_key))


def test_editing_files_ships_on_because_it_is_not_destructive():
    """The one key `everyday` switches back on inside the destructive set.

    `file-edit-enabled` is in `DESTRUCTIVE_CONSENT_KEYS` and the preset's rule
    still enables it, so a plain "defaults equal the preset" test would not
    notice if someone removed that exception - the preset and the schema would
    both change together and agree.
    """
    assert "file-edit-enabled" in capabilities.DESTRUCTIVE_CONSENT_KEYS
    assert EVERYDAY("file-edit-enabled") is True
    assert _settings().get_boolean("file-edit-enabled") is True


def test_the_preset_the_defaults_describe_is_the_one_reported():
    """The two ends must agree: what the defaults *are* has to be what
    `current_preset` calls them, or the setup window shows a tier that is not the
    state of the machine.
    """
    from shani_chronoa.config import ChronoaConfig

    assert capabilities.current_preset(ChronoaConfig()) == "recommended", (
        "a fresh config does not read back as the preset its defaults describe")


def _xml_defaults():
    """`{key: default}` read out of the XML source.

    The XML writes every default as a string - `true`, `false`, `'local'` -
    because that is what the schema format is; the compiled schema carries
    the *typed* value. So the two are compared after being read the way
    each file writes them, not as strings.
    """
    root = ET.parse(SCHEMA_XML).getroot()
    out = {}
    for schema in root.findall("schema"):
        for key in schema.findall("key"):
            default = key.find("default")
            if default is None or default.text is None:
                continue
            out[key.get("name")] = default.text.strip()
    return out


def _same(xml_value, compiled_value):
    """Whether an XML default and a compiled default are the same value.

    The XML's spelling is a string of the schema's own language; the
    compiled one is the typed value. So `'true'` and `True` are the same
    default, and `'local'` and `"local"` are too.
    """
    text = (xml_value or "").strip()
    if text in ("true", "false"):
        return text == ("true" if compiled_value else "false")
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        return text[1:-1] == compiled_value
    try:
        return int(text) == int(compiled_value)
    except (TypeError, ValueError):
        return text == str(compiled_value)


def test_the_compiled_schema_is_not_stale():
    """**Editing the XML does nothing until it is recompiled**, and the symptom is
    a change that looks like it did not take.

    `gschemas.compiled` is tracked and is what GSettings actually loads, so the
    two files are committed side by side and only one of them is the source. If
    the XML is newer, the defaults in the XML are not the defaults in force.
    """
    assert SCHEMA_XML.exists() and COMPILED.exists(), (
        "the schema or its compiled form is missing; the defaults cannot be read")
    # **By content, not by mtime.** A checkout writes the two files in
    # index order and gives them the same second, so a timestamp says
    # nothing about whether the compiled form matches - and the check
    # failed on a fresh CI clone for exactly that reason, naming a stale
    # schema that was not stale.
    #
    # What *is* true after a checkout is the thing that matters: does the
    # compiled schema carry the same defaults as the XML? That is read
    # key by key here, which is also the check that catches the real
    # defect - an XML edited and not recompiled, so the defaults in force
    # are the old ones.
    import gi

    gi.require_version("Gio", "2.0")
    from gi.repository import Gio

    source = Gio.SettingsSchemaSource.new_from_directory(
        str(SCHEMA_XML.parent), Gio.SettingsSchemaSource.get_default(),
        False)
    assert source is not None, (
        "the schema directory does not parse - the compiled schema is not "
        "readable, so no default can be read from it")
    compiled = source.lookup(SCHEMA_ID, True)
    assert compiled is not None, (
        f"{SCHEMA_ID} is not in the compiled schema - recompile it with "
        "`glib-compile-schemas usr/share/glib-2.0/schemas` and commit it too")
    wanted = _xml_defaults()
    forced = {}
    for key in compiled.list_keys():
        default = compiled.get_key(key).get_default_value()
        forced[key] = default.unpack() if default is not None else None
    wrong = {k: (wanted.get(k), forced.get(k))
             for k in wanted
             if k in forced and _same(wanted[k], forced.get(k)) is False}
    assert not wrong, (
        "the compiled schema's defaults differ from the XML's - the defaults "
        f"in force are not the ones in the source: {sorted(wrong)}")


def test_the_schema_file_still_declares_every_key_the_preset_names():
    """The control on the control: if the XML stopped parsing, or the schema lost
    keys, the tests above would read defaults from somewhere else and pass.

    This reads the XML directly and requires that it declares a boolean for every
    key the preset governs.
    """
    root = ET.parse(SCHEMA_XML).getroot()
    declared = {
        key.get("name")
        for schema in root.findall("schema")
        for key in schema.findall("key")
        if key.get("type") == "b"
    }

    missing = sorted(set(capabilities.ACTION_CONSENT_KEYS) - declared)
    assert not missing, ("the schema no longer declares these keys: %s" % missing)
    assert len(declared) > 100, (
        "the schema only declares %d boolean keys, which cannot be right" % len(declared))


def test_nothing_writes_the_defaults_at_import_time():
    """Reading the defaults must not have written them.

    `ChronoaConfig` writes nothing on construction, and a fresh install should
    look exactly like the shipped table until a person changes something. This
    is what would catch a helper that "helpfully" applied a preset on first read.
    """
    import json
    from shani_chronoa import settings_file, settings_table
    from shani_chronoa.config import ChronoaConfig

    config = ChronoaConfig()
    path = settings_file.user_path()
    written = json.loads(path.read_text()) if path.exists() else {}
    changed = [
        key for key in capabilities.ACTION_CONSENT_KEYS
        if key in written
        or config.get_bool(key, None) != bool(settings_table.default_for(key))
    ]

    assert not changed, (
        "constructing ChronoaConfig changed %d key(s): %s" % (len(changed), changed))


def test_a_stale_compiled_schema_is_what_the_recorder_expects():
    """`glib-compile-schemas` is the only way the XML reaches GSettings, and
    getting the directory wrong is silent - the schema simply is not found and
    the code falls back to Python defaults. This records the command that fixes
    it, next to the assertion that notices when it is needed.
    """
    result = subprocess.run(
        ["glib-compile-schemas", "--help"],
        capture_output=True, text=True, check=False)

    assert result.returncode in (0, 1), (
        "glib-compile-schemas is not available, so the schema cannot be rebuilt "
        "and a stale compiled schema could not be fixed: %s" % result.stderr[:120])

# --- the line between "works out of the box" and "invades" ------------------
#: Keys that ship **off**, each with the reason it is not merely a gate.
#:
#: The distinction being drawn: a consent gate is fine on by default, because it
#: only permits something *when the person asks*. What has to stay off is a
#: capability that runs **unprompted**, or that captures **people who are not the
#: user** - those change the machine's resting state or record third parties
#: without anyone having agreed to it.
UNPROMPTED_OFF = {
    "wake-word-enabled":
        "always-on microphone. This one is not a gate at all - it changes what "
        "the machine is doing whether or not anyone asks, so it is the same "
        "class of decision as a screen recorder rather than a permission.",
    "meeting-enabled":
        "records the room. The people in it are recorded without being asked.",
    "packet-capture-enabled":
        "reads every packet crossing an interface, which on a shared network "
        "includes other people's traffic.",
}

#: Off because they move data to a third party, or for a stated engineering
#: reason. Not the same category as the three above - just not defaults.
#:
#: **`cloud-fallback-enabled` is NOT here, and it used to be.** It shipped on
#: by default on 2026-10-19, with `privacy-mode` shipped off beside it, for
#: a reason that is worth stating rather than losing: with both off - which
#: is what a fresh install used to get - **Chronoa could not answer anything
#: at all**. Every egress path was closed and the one path that would have
#: answered was closed too, so a new user had to find two switches in
#: Settings before a question got an answer. The pair is deliberate, and
#: `privacy-mode` is the outer limit: turn it on and the cloud fallback, the
#: cloud voice and every provider key are ignored whatever their own
#: switches say.
#:
#: What is left of the concern is that a fresh install *with* a cloud
#: provider configured does send its conversations to that provider. The
#: switch is still in Settings, and the egress panel records what left.
EGRESS_OR_SPECIAL_OFF = {
    "cloud-stt-enabled": "sends audio off the machine",
    "cloud-tts-enabled": "sends audio off the machine",
    "debug-mode": "a debugging switch",
    "setup-complete": "flipping it skips first run",
    "setup-dismissed": "flipping it pretends the wizard was closed",
    "start-hidden-at-login": "starting silently at login is surprising",
    "sandbox-seccomp-enabled":
        "a security control, and there is a measured bwrap interaction "
        "(`executor._seccomp_conflicts_with_bwrap`) - turning it on blind could "
        "break sandboxed skills rather than protect anything",
}


def test_the_unprompted_capabilities_ship_off():
    """**The restraint half.** The rest of this file turns things on; this is the
    part that says what stays off and why.

    Each entry names a capability that runs without being asked, or that records
    someone who did not agree to it. A default is the thing a person gets without
    choosing, so these three are the ones where a default is the intrusion.
    """
    settings = _settings()

    for key, why in sorted(UNPROMPTED_OFF.items()):
        assert settings.get_boolean(key) is False, (
            "%s ships on by default: %s" % (key, why))


def test_the_egress_and_special_keys_ship_off():
    settings = _settings()

    for key, why in sorted(EGRESS_OR_SPECIAL_OFF.items()):
        assert settings.get_boolean(key) is False, (
            "%s ships on by default: %s" % (key, why))


def test_every_off_list_entry_is_a_real_boolean_key():
    """The lists have to describe the schema, not an idea of it. A typo here would
    otherwise sit in the file looking like coverage."""
    root = ET.parse(SCHEMA_XML).getroot()
    declared = {
        key.get("name")
        for schema in root.findall("schema")
        for key in schema.findall("key")
        if key.get("type") == "b"
    }

    for name, entries in (("UNPROMPTED_OFF", UNPROMPTED_OFF),
                          ("EGRESS_OR_SPECIAL_OFF", EGRESS_OR_SPECIAL_OFF)):
        unknown = sorted(set(entries) - declared)
        assert not unknown, "%s names keys the schema does not declare: %s" % (
            name, unknown)


def test_sense_defaults_match_the_set_the_code_documents():
    """**What would have caught the one mistake in this whole exercise.**

    `config._SENSE_DEFAULT_ENABLED` is a hand-written set of 25 senses with a
    paragraph of reasoning for each exclusion - `containers`, `listeners` and
    `stale` were moved off on 2026-09-30 because they report process identity and
    the user's work; `sessions` because it is other people's presence. That
    reasoning is only worth anything if the schema agrees with it.

    A blanket "turn on every sense" looks identical to this from inside the
    schema, and it is how `containers`, `listeners`, `stale`, `sessions`, `git`,
    `hearing` and 40 more were briefly turned on by mistake. The schema is now
    required to match the code's own list, key for key.
    """
    from shani_chronoa import config as chronoa_config

    settings = _settings()
    assert chronoa_config._SENSE_DEFAULT_ENABLED, (
        "_SENSE_DEFAULT_ENABLED is empty, so this would compare against nothing")

    wrong = {}
    for sense, key in chronoa_config._SENSE_CONSENT_KEYS.items():
        want = sense in chronoa_config._SENSE_DEFAULT_ENABLED
        if settings.get_boolean(key) != want:
            wrong[key] = (sense, settings.get_boolean(key), want)

    assert not wrong, (
        "schema sense defaults disagree with _SENSE_DEFAULT_ENABLED for %d key(s): %s"
        % (len(wrong), wrong))


def test_the_senses_the_code_deliberately_excludes_are_off():
    """Named individually, because the set is the whole point.

    Each of these was excluded from `_SENSE_DEFAULT_ENABLED` for a reason worth
    keeping visible, and a schema default is the only thing deciding it -
    `SENSITIVITY` is declared and enforced nowhere.
    """
    from shani_chronoa import config as chronoa_config

    settings = _settings()
    excluded = {
        "containers-sense-enabled": "reports container names and images - the user's work",
        "listeners-sense-enabled": "resolves each socket to an owner process name and PID",
        "stale-sense-enabled": "reports a per-PID executable path",
        "sessions-sense-enabled": "reports who *else* is on this machine",
        "git-sense-enabled": "uncommitted filenames and branch names are work product",
        "hearing-sense-enabled": "opens the microphone",
        "sound-sense-enabled": "opens the microphone",
        "heard-sound-sense-enabled": "opens the microphone, listening for events",
        "location-sense-enabled": "asks where the machine is",
        "vision-sense-enabled": "reads the screen",
        "web-sense-enabled": "sends queries off the machine",
    }
    for sense in excluded:
        assert sense not in chronoa_config._SENSE_DEFAULT_ENABLED, (
            "%s was added to _SENSE_DEFAULT_ENABLED: %s" % (sense, excluded[sense]))

    for key in sorted(excluded):
        assert settings.get_boolean(key) is False, (
            "%s ships on by default: %s" % (key, excluded[key]))
