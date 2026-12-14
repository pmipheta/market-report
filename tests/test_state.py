from datetime import datetime, timezone

from app import state


def test_already_sent_is_false_when_state_missing(tmp_path):
    path = tmp_path / "state.json"

    assert state.already_sent("2026-12-14", path) is False


def test_mark_sent_then_already_sent(tmp_path):
    path = tmp_path / "state.json"
    now = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)

    state.mark_sent("2026-12-14", now, path)

    assert state.already_sent("2026-12-14", path) is True
    assert state.already_sent("2026-12-15", path) is False
    assert state.load(path)["sent_at"] == now.isoformat()


def test_corrupt_state_is_treated_as_empty(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{not json", encoding="utf-8")

    assert state.load(path) == {}
    assert state.already_sent("2026-12-14", path) is False
