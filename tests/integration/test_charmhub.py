"""Integration tests: the real Charmhub API.

These validate the response-shape assumptions the unit tests' canned
fixtures cannot: that Charmhub still returns the JSON shapes the client
parses. They are not part of ``just unit``/``just functional`` and run
only in the integration CI workflow.
"""

from jubilant_prewire import _charmhub


def test_charm_info():
    info = _charmhub.get_charm_info("postgresql-k8s", "14/stable")
    assert info.type == "charm"
    assert info.name == "postgresql-k8s"
    assert info.id
    assert info.channel == "14/stable"
    oci = [r for r in info.resources if r.get("type") == "oci-image"]
    assert oci, "expected at least one oci-image resource"


def test_bundle_info():
    info = _charmhub.get_charm_info("cos-lite")
    assert info.type == "bundle"
    assert info.bundle_yaml
    charms = _charmhub.get_bundle_charms(info.bundle_yaml)
    names = [ref.name for ref in charms]
    assert "traefik-k8s" in names


def test_oci_image_manifest():
    info = _charmhub.get_charm_info("postgresql-k8s", "14/stable")
    oci = [r for r in info.resources if r.get("type") == "oci-image"]
    resource = oci[0]
    name = resource["name"]
    revision = resource["revision"]
    assert isinstance(name, str)
    assert isinstance(revision, int)
    manifest = _charmhub.get_oci_image_manifest(info.id, name, revision)
    assert manifest.image_name.startswith("registry.")
    assert "@" in manifest.image_name
    assert manifest.username
    assert manifest.password
