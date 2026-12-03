import pathlib

import pytest

from jubilant_prewire import _intercept


@pytest.mark.parametrize(
    ("charm", "expected"),
    [
        (pathlib.Path("/tmp/charm.chark"), None),
        ("./charm.chark", None),
        ("/tmp/charm.chark", None),
        ("ch:postgresql-k8s", "postgresql-k8s"),
        ("postgresql-k8s", "postgresql-k8s"),
        ("", None),
        (None, None),
        (123, None),
    ],
)
def test_classify(charm, expected):
    assert _intercept.classify(charm) == expected
