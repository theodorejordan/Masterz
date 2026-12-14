import pytest

from masterz import add, folders


@pytest.fixture(autouse=True)
def isolated_folders(tmp_path, monkeypatch):
    """Never read the real folder settings: each test starts with no library connected and the usual defaults."""
    monkeypatch.setattr(folders, "FOLDERS_FILE", tmp_path / "folders-settings.json")
    monkeypatch.setattr(folders, "DEFAULT_DOWNLOADS", tmp_path / "no-downloads")
    monkeypatch.setattr(folders, "DEFAULT_SOULSEEK", tmp_path / "no-soulseek")
    monkeypatch.setattr(add, "LAST_PICK_FILE", tmp_path / "last-pick.txt")
