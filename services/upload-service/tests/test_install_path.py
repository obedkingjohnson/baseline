"""Collector path resolution. The image path is shorter than the repo path."""

from pathlib import Path

import pytest

from app.services import install_scripts
from app.services.install_scripts import collector_path, find_collector


CONTAINER_FILE = "/app/app/services/install_scripts.py"


def test_shallow_container_path_does_not_raise(monkeypatch):
    monkeypatch.delenv("BASELINE_COLLECTOR_PATH", raising=False)
    # parents[4] does not exist for this path. A fixed index raises IndexError.
    assert find_collector(Path(CONTAINER_FILE)) is None


def test_walk_finds_the_collector_in_repo_and_container_layouts(tmp_path, monkeypatch):
    monkeypatch.delenv("BASELINE_COLLECTOR_PATH", raising=False)
    agent = tmp_path / "collectors" / "baseline-agent.py"
    agent.parent.mkdir()
    agent.write_text("agent")
    container = tmp_path / "app" / "services" / "install_scripts.py"
    container.parent.mkdir(parents=True)
    assert find_collector(container) == agent

    repo = tmp_path / "checkout"
    (repo / "collectors").mkdir(parents=True)
    repo_agent = repo / "collectors" / "baseline-agent.py"
    repo_agent.write_text("repo")
    nested = repo / "services" / "upload-service" / "app" / "services" / "install_scripts.py"
    nested.parent.mkdir(parents=True)
    assert find_collector(nested) == repo_agent


def test_env_override_wins_and_a_missing_override_does_not_search(tmp_path, monkeypatch):
    agent = tmp_path / "elsewhere" / "baseline-agent.py"
    agent.parent.mkdir()
    agent.write_bytes(b"from-env")
    (tmp_path / "collectors").mkdir()
    (tmp_path / "collectors" / "baseline-agent.py").write_text("walked")
    monkeypatch.setenv("BASELINE_COLLECTOR_PATH", str(agent))
    assert collector_path() == agent
    assert install_scripts.agent_bytes() == b"from-env"

    monkeypatch.setenv("BASELINE_COLLECTOR_PATH", str(tmp_path / "missing.py"))
    assert collector_path() is None
    with pytest.raises(FileNotFoundError):
        install_scripts.agent_bytes()


def test_app_imports_with_the_container_layout(tmp_path, monkeypatch):
    """Load this module as /app/app/services/install_scripts.py, then import the app.

    The old candidate list indexed parents[4] while the module was imported,
    which killed the process before /health existed.
    """
    agent = tmp_path / "baseline-agent.py"
    agent.write_bytes(b"container-agent")
    monkeypatch.setenv("BASELINE_COLLECTOR_PATH", str(agent))
    source = Path(install_scripts.__file__).read_text()
    namespace: dict = {"__file__": CONTAINER_FILE, "__name__": "container_install_scripts"}
    exec(compile(source, CONTAINER_FILE, "exec"), namespace)  # noqa: S102
    assert namespace["agent_bytes"]() == b"container-agent"

    monkeypatch.delenv("BASELINE_COLLECTOR_PATH")
    empty: dict = {"__file__": CONTAINER_FILE, "__name__": "container_install_scripts_missing"}
    exec(compile(source, CONTAINER_FILE, "exec"), empty)  # noqa: S102
    with pytest.raises(FileNotFoundError):
        empty["agent_bytes"]()

    from app.main import app

    assert any(getattr(route, "path", None) == "/health" for route in app.routes)
