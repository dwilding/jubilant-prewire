"""Functional tests: run the plugin through real pytest sessions.

Each test writes a small pytest project into a tmp dir and runs it as a
subprocess, so the plugin activates through its entry point exactly as it
does in a charm repo's integration tests. Subprocesses are required: the
plugin's state is module-global, so in-process runs would leak state
between the outer and inner sessions.
"""

import pathlib
import subprocess
import sys
import textwrap


def run_pytest(project_dir: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *args],
        cwd=project_dir,
        capture_output=True,
        text=True,
        check=False,
    )


def make_project(tmp_path, test_file: str) -> pathlib.Path:
    project = tmp_path / "project"
    project.mkdir()
    (project / "test_inner.py").write_text(textwrap.dedent(test_file))
    return project


def test_deploy_is_patched_during_session(tmp_path):
    project = make_project(
        tmp_path,
        """
        import jubilant
        from jubilant_prewire import _intercept

        def test_patched():
            assert jubilant.Juju.deploy.__name__ == "_patched_deploy"
            assert _intercept._original_deploy is not None
        """,
    )
    result = run_pytest(project)
    assert result.returncode == 0, result.stdout


def test_deploy_restored_after_session(tmp_path):
    # pytest_sessionfinish restores deploy after the tests run; observe it
    # from pytest_terminal_summary, a hook that runs after sessionfinish.
    project = make_project(
        tmp_path,
        """
        def test_placeholder():
            pass
        """,
    )
    (project / "conftest.py").write_text(
        textwrap.dedent(
            """
            def pytest_terminal_summary(terminalreporter):
                import jubilant

                assert jubilant.Juju.deploy.__name__ == "deploy"
            """
        )
    )
    result = run_pytest(project)
    assert result.returncode == 0, result.stdout


def test_deploy_flows_through_warm(tmp_path):
    project = make_project(
        tmp_path,
        """
        import jubilant
        from jubilant_prewire import _intercept

        def fake_deploy(self, charm, app=None, **kwargs):
            return ("deployed", charm, kwargs)

        _intercept._original_deploy = fake_deploy

        warmed = []

        def fake_warm(charm, channel):
            warmed.append((charm, channel))

        _intercept._warm = fake_warm

        def test_deploy():
            result = jubilant.Juju().deploy("postgresql-k8s", channel="14/stable")
            assert result == ("deployed", "postgresql-k8s", {"channel": "14/stable"})
            assert warmed == [("postgresql-k8s", "14/stable")]
        """,
    )
    result = run_pytest(project)
    assert result.returncode == 0, result.stdout


def test_deploy_survives_prewire_crash(tmp_path):
    project = make_project(
        tmp_path,
        """
        import jubilant
        from jubilant_prewire import _intercept

        def fake_deploy(self, charm, app=None, **kwargs):
            return "ok"

        _intercept._original_deploy = fake_deploy

        def exploding_warm(charm, channel):
            raise RuntimeError("boom")

        _intercept._warm = exploding_warm

        def test_deploy_despite_crash(capsys):
            assert jubilant.Juju().deploy("anything") == "ok"
            assert "prewire: unexpected error" in capsys.readouterr().out
        """,
    )
    result = run_pytest(project)
    assert result.returncode == 0, result.stdout


def test_local_charms_never_reach_charmhub(tmp_path):
    project = make_project(
        tmp_path,
        """
        import pathlib
        import jubilant
        from jubilant_prewire import _intercept

        def fake_deploy(self, charm, app=None, **kwargs):
            return "ok"

        _intercept._original_deploy = fake_deploy

        def fail_charmhub(*args, **kwargs):
            raise AssertionError("charmhub must not be reached")

        _intercept._charmhub.get_charm_info = fail_charmhub

        def test_local_deploys():
            juju = jubilant.Juju()
            assert juju.deploy(pathlib.Path("/tmp/local.chark")) == "ok"
            assert juju.deploy("./local.chark") == "ok"
            assert juju.deploy("/abs/local.chark") == "ok"
        """,
    )
    result = run_pytest(project)
    assert result.returncode == 0, result.stdout


def test_summary_printed_at_session_end(tmp_path):
    project = make_project(
        tmp_path,
        """
        from jubilant_prewire import _intercept

        def test_record_pull():
            _intercept._pulls.append(("postgresql-k8s", "14/stable", 1))
            _intercept._elapsed = 47.0
        """,
    )
    result = run_pytest(project, "-s")
    assert result.returncode == 0, result.stdout
    assert "prewire: pre-pulled 1 charms, pulled 1 images in 47s" in result.stdout


def test_no_summary_without_pulls(tmp_path):
    project = make_project(
        tmp_path,
        """
        def test_nothing():
            pass
        """,
    )
    result = run_pytest(project, "-s")
    assert result.returncode == 0, result.stdout
    assert "prewire:" not in result.stdout
