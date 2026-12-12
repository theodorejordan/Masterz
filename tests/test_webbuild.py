import os

from masterz import webbuild


def _touch(path, mtime):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x")
    os.utime(path, (mtime, mtime))


def test_missing_build_is_stale(tmp_path):
    _touch(tmp_path / "src" / "App.tsx", 100)
    assert webbuild.stale(tmp_path)


def test_build_newer_than_sources_is_fresh(tmp_path):
    _touch(tmp_path / "src" / "App.tsx", 100)
    _touch(tmp_path / "package.json", 100)
    _touch(tmp_path / "dist" / "index.html", 200)
    assert not webbuild.stale(tmp_path)


def test_edited_source_makes_build_stale(tmp_path):
    _touch(tmp_path / "dist" / "index.html", 200)
    _touch(tmp_path / "src" / "deep" / "Tracks.tsx", 300)
    assert webbuild.stale(tmp_path)


def test_build_without_sources_is_fresh(tmp_path):  # the demo's Docker image ships dist only
    _touch(tmp_path / "dist" / "index.html", 200)
    assert not webbuild.stale(tmp_path)


def test_packages_stale_when_lock_changes(tmp_path):
    _touch(tmp_path / "node_modules" / ".package-lock.json", 200)
    _touch(tmp_path / "package-lock.json", 100)
    assert not webbuild.packages_stale(tmp_path)
    _touch(tmp_path / "package-lock.json", 300)
    assert webbuild.packages_stale(tmp_path)
