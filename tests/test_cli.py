from typer.testing import CliRunner

from masterz import folders, serato
from masterz.cli import app
from tests.test_serato import make_library

runner = CliRunner()


def test_commands_need_a_connected_library():
    result = runner.invoke(app, ["crates"])
    assert result.exit_code == 1 and "masterz connect" in result.output


def test_connect_a_folder_then_list_crates(tmp_path):
    lib = make_library(tmp_path, {"House": ["a.mp3"]})
    assert runner.invoke(app, ["connect", str(tmp_path / "elsewhere")]).exit_code == 1
    result = runner.invoke(app, ["connect", str(tmp_path)])  # the folder holding _Serato_ is enough
    # rich wraps the line at 80 columns, and a long temp path (CI) moves the break into the phrase
    assert result.exit_code == 0 and "1 crates, 1 tracks" in " ".join(result.output.split())
    assert folders.serato_dir() == lib
    assert "House" in runner.invoke(app, ["crates"]).output


def test_connect_scans_when_no_folder_is_given(tmp_path, monkeypatch):
    lib = make_library(tmp_path, {"House": ["a.mp3"]})
    empty = make_library(tmp_path / "usb", {})
    monkeypatch.setattr(serato, "scan", lambda: ([serato.inspect(empty, "USB"), serato.inspect(lib, "Music folder")], []))
    assert runner.invoke(app, ["connect"]).exit_code == 0  # the empty one is ignored: one usable library
    assert folders.serato_dir() == lib

    folders.save(serato=None)
    other = make_library(tmp_path / "other", {"Disco": ["b.mp3"]})
    monkeypatch.setattr(serato, "scan", lambda: ([serato.inspect(lib, "Music folder"), serato.inspect(other, "USB")], []))
    result = runner.invoke(app, ["connect"])
    assert result.exit_code == 1 and "pick one" in result.output and folders.serato_dir() is None

    monkeypatch.setattr(serato, "scan", lambda: ([], [tmp_path / "x"]))
    assert runner.invoke(app, ["connect"]).exit_code == 1
