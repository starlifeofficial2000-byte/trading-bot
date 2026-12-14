import pytest

from app import notify, push


@pytest.fixture(autouse=True)
def _tmp_data(tmp_path, monkeypatch):
    """Keep test alerts and phones out of the real data/ folder."""
    monkeypatch.setattr(notify, "HISTORY_FILE", tmp_path / "alerts.json")
    monkeypatch.setattr(push, "DEVICES_FILE", tmp_path / "devices.json")
    notify._sent.clear()
    notify._logged.clear()
