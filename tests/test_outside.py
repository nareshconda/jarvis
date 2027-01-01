"""Nothing is asked of the internet by itself."""


def test_no_lookup_of_where_you_are(home, monkeypatch):
    import location_service as place

    def never(*a, **k):
        raise AssertionError("asked an outside site where this home is")
    monkeypatch.setattr(place, "_fetch_server_ip_location", never)
    monkeypatch.setattr(place, "_geolocate_specific_ip", never)
    with home.app.test_request_context("/", headers={"X-Forwarded-For": "8.8.8.8"}):
        assert place.resolve_user_location() == place.DEFAULT_LOCATION


def test_pages_load_nothing_from_elsewhere(home):
    import glob
    import os
    import re
    here = os.path.dirname(os.path.abspath(home.__file__))
    for f in glob.glob(here + "/templates/*.html") + glob.glob(here + "/static/*.css"):
        with open(f, encoding="utf-8") as t:
            text = t.read()
        assert not re.search(r"""(?:src|href)=["'](?:https?:)?//(?!github\.com)|@import|url\(["']?(?:https?:)?//""", text), os.path.basename(f)
