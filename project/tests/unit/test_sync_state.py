import json

from project.backend.ingestion.sync_state import SyncState


def test_unknown_article_is_not_processed(tmp_path):
    state = SyncState(tmp_path / "state.json")
    assert not state.is_processed("VWS.CO", "article-1")
    assert state.get_status("VWS.CO", "article-1") is None


def test_processed_state_is_ticker_specific(tmp_path):
    state = SyncState(tmp_path / "state.json")
    state.mark_processed("VWS.CO", "article-1", "processed")
    state.mark_processed("MAERSK-B.CO", "article-1", "irrelevant")
    assert state.is_processed("VWS.CO", "article-1")
    assert state.is_processed("MAERSK-B.CO", "article-1")
    assert state.get_status("VWS.CO", "article-1") == "processed"
    assert state.get_status("MAERSK-B.CO", "article-1") == "irrelevant"
    assert not state.is_processed("ENR.DE", "article-1")


def test_save_and_reload(tmp_path):
    path = tmp_path / "nested" / "state.json"
    state = SyncState(path)
    state.mark_processed("VWS.CO", "article-1", "processed")
    state.save()
    state.mark_processed("VWS.CO", "article-2", "irrelevant")
    state.save()

    restored = SyncState(path)
    assert restored.get_status("VWS.CO", "article-1") == "processed"
    assert restored.get_status("VWS.CO", "article-2") == "irrelevant"
    assert json.loads(path.read_text()) == restored.state
    assert not path.with_suffix(".tmp").exists()
