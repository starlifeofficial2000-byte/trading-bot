import pytest

from app import config, notify, push, results


@pytest.fixture(autouse=True)
def _tmp_data(tmp_path, monkeypatch):
    """Keep test alerts and phones out of the real data/ folder."""
    monkeypatch.setattr(notify, "HISTORY_FILE", tmp_path / "alerts.json")
    monkeypatch.setattr(push, "DEVICES_FILE", tmp_path / "devices.json")
    monkeypatch.setattr(results, "RESULTS_FILE", tmp_path / "results.json")
    monkeypatch.setattr(config, "SUPPLY_DEMAND", False)   # tests build no 1H candles; zone tests turn it on
    notify._sent.clear()
    notify._logged.clear()
