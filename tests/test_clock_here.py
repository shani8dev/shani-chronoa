"""get_datetime: a model that says place="here" means where the person is."""
from shani_chronoa.skills import clock


def test_here_is_the_local_clock_not_a_place_to_look_up(monkeypatch):
    def no_lookup(place):
        raise AssertionError("looked up %r on the web" % place)

    monkeypatch.setattr(clock, "_geocoded_zone", no_lookup)
    for word in ("here", "Here", "current location", "my_location", "local time"):
        out = clock._run({"place": word})
        assert not out.startswith("In "), (word, out)       # the local clock's words, no place named


def test_a_real_place_is_still_looked_up():
    out = clock._run({"place": "Tokyo"})
    assert out.startswith("In Tokyo it is") and "Asia/Tokyo" in out
