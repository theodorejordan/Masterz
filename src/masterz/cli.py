"""Command line: list crates, analyse crates. Nothing here changes a music file."""

from pathlib import Path

import typer
from rich.console import Console
from rich.progress import Progress

from masterz import serato
from masterz.report import measure_all, write_report

app = typer.Typer(no_args_is_help=True, add_completion=False)
console = Console()


@app.command()
def crates() -> None:
    """List Serato crates and their track counts."""
    for crate in serato.list_crates():
        depth = len(crate.parts) - 1
        console.print(f"{'  ' * depth}{crate.parts[-1]}  [dim]{len(serato.crate_tracks(crate))}[/dim]")


@app.command()
def report(names: list[str] = typer.Argument(..., help='Crate names; subcrates are included ("2027" = 2027 and all under it)')) -> None:
    """Measure the tracks of some crates and write reports/<name>.md and .csv."""
    paths: dict[Path, None] = {}
    for name in names:
        found = serato.tracks_under(name)
        if not found:
            raise typer.BadParameter(f"no crate or empty crate: {name}")
        paths.update(dict.fromkeys(found))
    existing = [p for p in paths if p.exists()]
    missing = [f"{p}: file not found" for p in paths if not p.exists()]
    console.print(f"{len(existing)} tracks" + (f", {len(missing)} missing" if missing else ""))

    with Progress(console=console) as progress:
        task = progress.add_task("Measuring", total=len(existing))
        measured, errors = measure_all(existing, lambda done, total, p: progress.update(task, completed=done))
    md = write_report(" + ".join(names), measured, missing + errors)
    console.print(f"Report: {md}")
