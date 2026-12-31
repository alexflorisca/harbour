"""Settings from before the rename, as RECALL_ variables, still work."""


def test_recall_names_stand_in_for_harbour_names(tmp_path, monkeypatch):
    from app.config import get_settings

    monkeypatch.delenv("HARBOUR_DATA_DIR", raising=False)
    monkeypatch.delenv("HARBOUR_PUBLIC_URL", raising=False)
    monkeypatch.setenv("RECALL_DATA_DIR", str(tmp_path / "old"))
    monkeypatch.setenv("RECALL_PUBLIC_URL", "https://old.example")
    get_settings.cache_clear()
    s = get_settings()
    assert s.data_dir == tmp_path / "old" and s.public_url == "https://old.example"

    # A changed old value is followed, and a new name wins over an old one.
    monkeypatch.setenv("RECALL_DATA_DIR", str(tmp_path / "older"))
    monkeypatch.setenv("HARBOUR_PUBLIC_URL", "https://new.example")
    get_settings.cache_clear()
    s = get_settings()
    assert s.data_dir == tmp_path / "older" and s.public_url == "https://new.example"

    monkeypatch.delenv("RECALL_DATA_DIR")
    monkeypatch.delenv("RECALL_PUBLIC_URL")
    import os

    from app.config import use_old_names

    use_old_names()
    assert "HARBOUR_DATA_DIR" not in os.environ
