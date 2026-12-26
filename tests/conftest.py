import pytest


@pytest.fixture(autouse=True)
def pc_control_switched_off(tmp_path, monkeypatch):
    """Tests must not depend on, or change, this PC's own setting and log."""

    from control import agent

    monkeypatch.setattr(agent, "STATE_PATH", tmp_path / "pc_control.json")
    monkeypatch.setattr(agent, "LOG_PATH", tmp_path / "pc_control.log")
