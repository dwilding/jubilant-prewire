import json

import pytest

from jubilant_prewire import _charmhub


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self._payload).encode()


@pytest.fixture()
def http(monkeypatch):
    calls = []
    responses = []

    def fake_urlopen(request, timeout=None):
        calls.append(request)
        return FakeResponse(responses.pop(0))

    monkeypatch.setattr(_charmhub.urllib.request, "urlopen", fake_urlopen)
    return {"calls": calls, "responses": responses}


def test_get_charm_info(http):
    # The response shape from DESIGN.md's "Charmhub API response shapes".
    http["responses"].append(
        {
            "id": "y2vuZHGLElMmdfcL4q1zJayL9utaheIa",
            "name": "postgresql-k8s",
            "type": "charm",
            "default-release": {
                "channel": {"name": "14/stable"},
                "resources": [{"name": "postgresql-image", "type": "oci-image", "revision": 208}],
                "revision": {"revision": 925, "version": "14"},
            },
        }
    )
    info = _charmhub.get_charm_info("postgresql-k8s", "14/stable")
    assert info.id == "y2vuZHGLElMmdfcL4q1zJayL9utaheIa"
    assert info.type == "charm"
    assert info.channel == "14/stable"
    assert info.resources == [{"name": "postgresql-image", "type": "oci-image", "revision": 208}]
    assert info.bundle_yaml is None
    # Channel is passed through and the fields parameter selects resources.
    assert http["calls"][0].full_url == (
        "https://api.charmhub.io/v2/charms/info/postgresql-k8s"
        "?fields=default-release.resources%2Cdefault-release.revision"
        "&channel=14%2Fstable"
    )


def test_get_charm_info_bundle(http):
    http["responses"].append(
        {
            "id": "66OyiQ94SPfNCh8uYMSsJqgntevNtDLo",
            "name": "cos-lite",
            "type": "bundle",
            "default-release": {
                "resources": [],
                "revision": {
                    "bundle-yaml": "applications:\n  alertmanager:\n    charm: alertmanager-k8s\n"
                },
            },
        }
    )
    info = _charmhub.get_charm_info("cos-lite")
    assert info.type == "bundle"
    assert info.bundle_yaml is not None
    assert _charmhub.get_bundle_charms(info.bundle_yaml) == [
        _charmhub.CharmRef(name="alertmanager-k8s", channel=None)
    ]


def test_get_oci_image_manifest(http):
    http["responses"].append(
        {
            "ImageName": "registry.jujucharms.com/charm/x/img@sha256:abc",
            "Username": "docker-registry",
            "Password": "macaroon",
        }
    )
    manifest = _charmhub.get_oci_image_manifest("ID1", "postgresql-image", 208)
    assert manifest.image_name == "registry.jujucharms.com/charm/x/img@sha256:abc"
    assert manifest.username == "docker-registry"
    assert manifest.password == "macaroon"
    assert http["calls"][0].full_url == (
        "https://api.charmhub.io/api/v1/resources/download/charm_ID1.postgresql-image_208"
    )


def test_get_json_retries_transient_failures(http, monkeypatch):
    monkeypatch.setattr(_charmhub.time, "sleep", lambda s: None)
    attempts = []

    def flaky(request, timeout=None):
        attempts.append(request)
        if len(attempts) < 3:
            raise OSError("connection reset")
        return FakeResponse({"ok": True})

    monkeypatch.setattr(_charmhub.urllib.request, "urlopen", flaky)
    assert _charmhub._get_json("https://example.com") == {"ok": True}
    assert len(attempts) == 3
