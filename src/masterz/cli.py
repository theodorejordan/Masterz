"""Command line: connect a library, list crates, analyse, master, undo, and `serve` the app. Only `master` and `undo` change music files."""

from pathlib import Path

import typer
from rich.console import Console
from rich.progress import Progress

from masterz import folders
from masterz import master as mastering
from masterz import serato, tags
from masterz.classify import Rules, classify
from masterz.report import measure_all, remember, write_report

app = typer.Typer(add_completion=False)
console = Console()


@app.callback(invoke_without_command=True)
def main(ctx: typer.Context) -> None:
    """Masterz on its own opens the app (the same as `masterz serve`); `masterz --help` lists the commands."""
    if ctx.invoked_subcommand is None:
        serve(port=8765, open_browser=True)


def need_library() -> None:
    if serato.current_dir() is None:
        console.print("[red]No Serato library is connected.[/red] Run `masterz connect`, or connect it in the app.")
        raise typer.Exit(1)


@app.command()
def connect(path: Path | None = typer.Argument(None, help="The _Serato_ folder, or the folder holding it; default: look in the usual places")) -> None:
    """Connect the Serato library the app and the commands read (the same choice as the app's start page)."""
    if path is not None:
        try:
            candidates = [serato.inspect(serato.resolve_folder(path.expanduser()))]
        except ValueError as e:
            console.print(f"[red]{e}[/red]")
            raise typer.Exit(1)
    else:
        candidates, looked = serato.scan()
        if not candidates:
            console.print("[red]No _Serato_ folder found[/red] in: " + ", ".join(folders.tilde(p) for p in looked))
            console.print("Give its folder: `masterz connect /path/to/_Serato_`")
            raise typer.Exit(1)
    usable = [c for c in candidates if not c.empty]
    if not usable:
        console.print("[red]That library has no crates.[/red]")
        raise typer.Exit(1)
    if len(usable) > 1:
        for c in usable:
            console.print(f"{folders.tilde(c.path)}  [dim]{c.crates} crates, {c.tracks} tracks[/dim]")
        console.print("Several libraries found: pick one with `masterz connect <folder>`.")
        raise typer.Exit(1)
    folders.save(serato=usable[0].path)
    console.print(f"Connected {folders.tilde(usable[0].path)}: {usable[0].crates} crates, {usable[0].tracks} tracks.")


@app.command()
def crates() -> None:
    """List Serato crates and their track counts."""
    need_library()
    for crate in serato.list_crates():
        depth = len(crate.parts) - 1
        console.print(f"{'  ' * depth}{crate.parts[-1]}  [dim]{len(serato.crate_tracks(crate))}[/dim]")


def crate_paths(names: list[str]) -> list[Path]:
    need_library()
    paths: dict[Path, None] = {}
    for name in names:
        found = serato.tracks_under(name)
        if not found:
            raise typer.BadParameter(f"no crate or empty crate: {name}")
        paths.update(dict.fromkeys(found))
    return list(paths)


@app.command()
def report(names: list[str] = typer.Argument(..., help='Crate names; subcrates are included ("2027" = 2027 and all under it)')) -> None:
    """Measure the tracks of some crates and write reports/<name>.md and .csv."""
    paths = crate_paths(names)
    existing = [p for p in paths if p.exists()]
    missing = [f"{p}: file not found" for p in paths if not p.exists()]
    console.print(f"{len(existing)} tracks" + (f", {len(missing)} missing" if missing else ""))

    with Progress(console=console) as progress:
        task = progress.add_task("Measuring", total=len(existing))
        measured, errors = measure_all(existing, lambda done, total, p: progress.update(task, completed=done))
    md = write_report(" + ".join(names), measured, missing + errors)
    console.print(f"Report: {md}")


@app.command()
def master(
    names: list[str] = typer.Argument(..., help="Crate names (subcrates included)"),
    include_flagged: bool = typer.Option(False, help="Also master tracks on the re-download list"),
    yes: bool = typer.Option(False, "--yes", help="Don't ask for confirmation"),
) -> None:
    """Master the tracks of some crates in place (originals backed up to ~/Masterz Backup)."""
    if mastering.serato_running():
        raise typer.Exit(console.print("[red]Serato is open: close it first.[/red]") or 1)
    paths = [p for p in crate_paths(names) if p.exists()]
    with Progress(console=console) as progress:
        task = progress.add_task("Measuring", total=len(paths))
        measured, errors = measure_all(paths, lambda done, total, p: progress.update(task, completed=done))

    todo, skipped = [], []
    for m in measured:
        p, v = Path(m.path), classify(m)
        if tags.read_masterz(p):
            skipped.append((p, "already mastered by Masterz"))
        elif reason := mastering.left_alone_reason(p, Rules()):
            skipped.append((p, f"left as is before: {reason}"))
        elif not v.touched:
            skipped.append((p, v.verdict))
        elif v.redownload and not include_flagged:
            skipped.append((p, "re-download list: " + ", ".join(v.flags)))
        elif p.suffix.lower() not in (".mp3", ".wav", ".aif", ".aiff"):
            skipped.append((p, f"{p.suffix} not handled yet"))
        else:
            todo.append((p, m, v))
    for p, why in skipped:
        console.print(f"[dim]skip  {p.stem}  ({why})[/dim]")
    for p, m, v in todo:
        console.print(f"master  {p.stem}  [dim]{m.lufs:.1f} LUFS, {v.verdict}[/dim]")
    if not todo or not (yes or typer.confirm(f"Master {len(todo)} tracks in place?")):
        return

    for p, m, v in todo:
        outcome, r = mastering.master_one(p, m, v, Rules())
        if outcome == "done":
            remember(p, r.after)
            console.print(f"[green]done[/green]  {p.stem}: {r.lufs_before:.1f} → {r.lufs_after:.1f} LUFS, "
                          f"peak {r.true_peak_after:.1f} dBTP, limiting {r.max_reduction_db:.1f} dB ({r.mode})")
        elif outcome == "left-alone":
            mastering.record_left_alone(p, r, Rules())
            console.print(f"[dim]left as is[/dim]  {p.stem}: {r}")
        else:  # one track failing must not stop the others; nothing was written for it
            console.print(f"[red]failed[/red]  {p.stem}: {r}")
    console.print(f"Backups and log: {mastering.BACKUP_DIR}")


@app.command()
def undo(names: list[str] = typer.Argument(..., help="Crate names (subcrates included)")) -> None:
    """Put back the original files of the tracks Masterz mastered in some crates."""
    done = 0
    for p in crate_paths(names):
        if p.exists() and tags.read_masterz(p) and mastering.backup_path(p).exists():
            mastering.undo(p)
            console.print(f"restored  {p.stem}")
            done += 1
    console.print(f"{done} tracks restored")


@app.command()
def serve(port: int = 8765, open_browser: bool = typer.Option(True, "--open/--no-open")) -> None:
    """Start the app on http://127.0.0.1:<port> (local only)."""
    import threading
    import webbrowser

    import uvicorn

    import shutil

    from masterz import webbuild

    if not webbuild.ensure(console):
        raise typer.Exit(1)
    url = f"http://127.0.0.1:{port}"
    # Required tools (README): without them, analysis or turning MP3s down fails track by track
    missing = [tool for tool in ("ffmpeg", "mp3gain") if shutil.which(tool) is None]
    if missing:
        console.print(f"[yellow]Missing: {', '.join(missing)}. Install with: brew install {' '.join(missing)}[/yellow]")
    console.print(f"Masterz: {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    uvicorn.run("masterz.server:app", host="127.0.0.1", port=port, log_level="warning")


demo_app = typer.Typer(no_args_is_help=True, help="The hosted demo's library (see demo.py).")
app.add_typer(demo_app, name="demo")


@demo_app.command("build")
def demo_build() -> None:
    """Build demo/library/ from demo/tracks.json and demo/source/: the files, their crates, their measurements."""
    from masterz import demo

    with console.status("Building the demo library…"):
        data = demo.build()
    console.print(f"{len(data['measurements'])} tracks in {len(data['crates'])} crates → {demo.LIBRARY}")
    console.print("Try it: MASTERZ_DEMO=1 uv run masterz serve")
