import subprocess

import pytest

from jubilant_prewire import _containerd


class FakeResult:
    def __init__(self, returncode=0, stderr=b""):
        self.returncode = returncode
        self.stderr = stderr


@pytest.fixture()
def run_calls(monkeypatch):
    calls = []
    responses = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if responses:
            response = responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return response
        return FakeResult()

    monkeypatch.setattr(_containerd.subprocess, "run", fake_run)
    return {"calls": calls, "responses": responses}


def test_pull_image_command(run_calls, monkeypatch):
    monkeypatch.setattr(_containerd.time, "sleep", lambda s: None)
    assert _containerd.pull_image("img:1", "user", "pass", "ctr", "sock")
    assert run_calls["calls"] == [
        [
            "sudo",
            "-n",
            "--",
            "ctr",
            "--address",
            "sock",
            "-n",
            "k8s.io",
            "image",
            "pull",
            "--user",
            "user:pass",
            "img:1",
        ]
    ]


def test_pull_image_retries_then_succeeds(run_calls, monkeypatch):
    monkeypatch.setattr(_containerd.time, "sleep", lambda s: None)
    run_calls["responses"].extend(
        [
            FakeResult(returncode=1, stderr=b"boom"),
            FakeResult(returncode=0),
        ]
    )
    assert _containerd.pull_image("img:1", "u", "p", "ctr", "sock")
    assert len(run_calls["calls"]) == 2


def test_pull_image_gives_up_after_five_attempts(run_calls, monkeypatch):
    monkeypatch.setattr(_containerd.time, "sleep", lambda s: None)
    run_calls["responses"].extend([FakeResult(returncode=1)] * 5)
    assert not _containerd.pull_image("img:1", "u", "p", "ctr", "sock")
    assert len(run_calls["calls"]) == 5


def test_pull_image_credentials_redacted(run_calls, monkeypatch, caplog):
    monkeypatch.setattr(_containerd.time, "sleep", lambda s: None)
    with caplog.at_level("DEBUG", logger="prewire"):
        _containerd.pull_image("img:1", "secret-user", "secret-pass", "ctr", "sock")
    assert "secret-user" not in caplog.text
    assert "secret-pass" not in caplog.text
    assert "<credentials>" in caplog.text


def test_find_socket_skips_dead_socket(run_calls, monkeypatch, tmp_path):
    monkeypatch.setattr(_containerd.shutil, "which", lambda n: "/usr/bin/sudo")
    dead = tmp_path / "dead.sock"
    live = tmp_path / "live.sock"
    dead.touch()
    live.touch()
    monkeypatch.setattr(_containerd, "_SOCKET_CANDIDATES", [str(dead), str(live)])
    run_calls["responses"].extend([FakeResult(returncode=1), FakeResult(returncode=0)])
    assert _containerd.find_socket("ctr") == str(live)
    assert run_calls["calls"] == [
        ["sudo", "-n", "--", "ctr", "--address", str(dead), "-n", "k8s.io", "version"],
        ["sudo", "-n", "--", "ctr", "--address", str(live), "-n", "k8s.io", "version"],
    ]


def test_find_socket_probe_timeout_treated_as_dead(run_calls, monkeypatch, tmp_path):
    monkeypatch.setattr(_containerd.shutil, "which", lambda n: "/usr/bin/sudo")
    sock = tmp_path / "sock"
    sock.touch()
    monkeypatch.setattr(_containerd, "_SOCKET_CANDIDATES", [str(sock)])
    run_calls["responses"].append(subprocess.TimeoutExpired(cmd="ctr", timeout=10))
    assert _containerd.find_socket("ctr") is None
