import pytest

from jubilant_prewire import _charmhub, _intercept


@pytest.fixture(autouse=True)
def reset_state():
    """Reset _intercept's module state around each test."""
    saved = (
        _intercept._warmed.copy(),
        list(_intercept._pulls),
        list(_intercept._bundle_pulls),
        _intercept._elapsed,
        _intercept._ctr,
        _intercept._socket,
        _intercept._discovered,
    )
    _intercept._warmed.clear()
    _intercept._pulls.clear()
    _intercept._bundle_pulls.clear()
    _intercept._elapsed = 0.0
    _intercept._ctr = "/fake/ctr"
    _intercept._socket = "/fake/sock"
    _intercept._discovered = True
    yield
    (
        _intercept._warmed,
        _intercept._pulls,
        _intercept._bundle_pulls,
        _intercept._elapsed,
        _intercept._ctr,
        _intercept._socket,
        _intercept._discovered,
    ) = saved
    _intercept._warmed.clear()
    _intercept._warmed.update(saved[0])
    _intercept._pulls[:] = saved[1]
    _intercept._bundle_pulls[:] = saved[2]


def _charm_info(name="postgresql-k8s", *, type="charm", resources=None, bundle_yaml=None):
    return _charmhub.CharmInfo(
        id="ID1",
        name=name,
        type=type,
        channel="14/stable",
        resources=resources or [],
        bundle_yaml=bundle_yaml,
    )


@pytest.fixture()
def externals(monkeypatch):
    calls = {"charmhub": [], "pulls": []}

    def fake_get_charm_info(charm, channel=None):
        calls["charmhub"].append((charm, channel))
        return controller["info"]

    def fake_get_manifest(charm_id, resource_name, revision):
        return _charmhub.ImageManifest("registry.example/img@sha256:x", "u", "p")

    def fake_pull(image, username, password, ctr, socket):
        calls["pulls"].append(image)
        return True

    monkeypatch.setattr(_intercept._charmhub, "get_charm_info", fake_get_charm_info)
    monkeypatch.setattr(_intercept._charmhub, "get_oci_image_manifest", fake_get_manifest)
    monkeypatch.setattr(_intercept._containerd, "pull_image", fake_pull)
    controller = {"info": _charm_info()}
    return controller, calls


def test_warm_pulls_oci_image_resources(externals):
    controller, calls = externals
    controller["info"] = _charm_info(
        resources=[{"name": "postgresql-image", "type": "oci-image", "revision": 208}]
    )
    _intercept._warm("postgresql-k8s", "14/stable")
    assert calls["charmhub"] == [("postgresql-k8s", "14/stable")]
    assert len(calls["pulls"]) == 1
    assert _intercept._pulls == [("postgresql-k8s", "14/stable", 1)]


def test_warm_dedupes_by_charm_and_channel(externals):
    controller, calls = externals
    controller["info"] = _charm_info(
        resources=[{"name": "img", "type": "oci-image", "revision": 1}]
    )
    _intercept._warm("postgresql-k8s", "14/stable")
    _intercept._warm("postgresql-k8s", "14/stable")
    assert len(calls["pulls"]) == 1
    # A different channel is a different key: warmed again.
    _intercept._warm("postgresql-k8s", "16/edge")
    assert calls["charmhub"] == [
        ("postgresql-k8s", "14/stable"),
        ("postgresql-k8s", "16/edge"),
    ]


def test_warm_marks_charm_done_even_on_charmhub_failure(externals, monkeypatch):
    def boom(charm, channel=None):
        raise OSError("charmhub down")

    monkeypatch.setattr(_intercept._charmhub, "get_charm_info", boom)
    _intercept._warm("postgresql-k8s", None)
    _intercept._warm("postgresql-k8s", None)
    # The second warm is a no-op: the charm was recorded as warmed either way.
    assert ("postgresql-k8s", None) in _intercept._warmed


def test_warm_skips_non_oci_resources(externals):
    controller, calls = externals
    controller["info"] = _charm_info(resources=[{"name": "readme", "type": "file", "revision": 3}])
    _intercept._warm("postgresql-k8s", None)
    assert calls["pulls"] == []
    assert _intercept._pulls == []


def test_patched_deploy_never_breaks_deploy(monkeypatch):
    def real_deploy(self, charm, app=None, **kwargs):
        return "deployed"

    monkeypatch.setattr(_intercept, "_original_deploy", real_deploy)

    def exploding_warm(charm, channel):
        raise RuntimeError("prewire exploded")

    monkeypatch.setattr(_intercept, "_warm", exploding_warm)
    assert _intercept._patched_deploy(None, "postgresql-k8s", app="pg") == "deployed"


def test_install_uninstall_roundtrip():
    import jubilant

    original = jubilant.Juju.deploy
    try:
        _intercept.install()
        assert jubilant.Juju.deploy is _intercept._patched_deploy
    finally:
        _intercept.uninstall()
    assert jubilant.Juju.deploy is original
    assert _intercept._original_deploy is None
