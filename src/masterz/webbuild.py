"""Keep the app's frontend (web/dist) in step with its sources, so `masterz serve` never shows an old screen.

`serve` calls `ensure` first: if web/dist is missing, or older than a file in web/src or the build's config, it runs
`npm install` (when the packages are missing or changed) and `npm run build`. Needs Node; without it, an existing
build is served with a warning, and a missing one stops with how to install Node.
"""

import shutil
import subprocess
from pathlib import Path

from masterz.report import PROJECT_DIR

WEB = PROJECT_DIR / "web"
CONFIG = ("package.json", "package-lock.json", "vite.config.ts", "tsconfig.json")


def _newest(paths) -> float:
    return max((p.stat().st_mtime for p in paths if p.is_file()), default=0.0)


def sources(web: Path = WEB) -> list[Path]:
    return [p for p in (web / "src").rglob("*")] + [web / name for name in CONFIG]


def stale(web: Path = WEB) -> bool:
    """True when web/dist is missing or older than a source or config file."""
    built = web / "dist" / "index.html"
    if not built.is_file():
        return True
    return _newest(sources(web)) > built.stat().st_mtime


def packages_stale(web: Path = WEB) -> bool:
    """True when node_modules is missing or older than the lock file (npm writes node_modules/.package-lock.json)."""
    installed = web / "node_modules" / ".package-lock.json"
    if not installed.is_file():
        return True
    return _newest([web / "package.json", web / "package-lock.json"]) > installed.stat().st_mtime


def ensure(console, web: Path = WEB) -> bool:
    """Build the frontend if it's out of date. False only when there is nothing to serve."""
    if not stale(web):
        return True
    has_build = (web / "dist" / "index.html").is_file()
    if shutil.which("npm") is None:
        if has_build:
            console.print("[yellow]The app's screens are older than their sources, and Node isn't installed to rebuild them "
                          "(brew install node). Serving the old ones.[/yellow]")
            return True
        console.print("[red]The app's screens aren't built and Node isn't installed.[/red] Install it: brew install node")
        return False
    try:
        if packages_stale(web):
            with console.status("Installing the app's packages (first launch or update)…"):
                subprocess.run(["npm", "install", "--no-audit", "--no-fund"], cwd=web, check=True, capture_output=True, text=True)
        with console.status("Building the app's screens…"):
            subprocess.run(["npm", "run", "build"], cwd=web, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Building the app failed[/red] ({' '.join(e.cmd)}):\n{(e.stdout or '')[-2000:]}{(e.stderr or '')[-2000:]}")
        if has_build:
            console.print("[yellow]Serving the previous build.[/yellow]")
            return True
        return False
    console.print("App screens rebuilt.")
    return True
