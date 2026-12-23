"""Record the README's tour: docs/media/tour.webp (animated, with zooms) and docs/media/screenshot.png.

    uv run --with playwright --with pillow --with numpy python docs/media/record.py

Starts the app in demo mode (free-licence tracks, never your library) on a spare port, plays a scenario in a
headless browser, then zooms on each feature while it edits the recording. Needs ffmpeg and a built web/dist.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.sync_api import Locator, Page, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
VIEW_W, VIEW_H = 1280, 720  # CSS pixels of the browser window
SCALE = 2  # recorded at 2x, so zooms stay sharp
OUT_W, OUT_H = 960, 540  # the WebP: small on purpose, it lives in the repo (aim: under 3 MB)
FPS = 12
EASE_S = 0.7  # how long a zoom move takes

# A dot that follows the mouse: a headless browser draws no cursor
CURSOR_JS = """
addEventListener('DOMContentLoaded', () => {
  const c = document.createElement('div');
  c.id = 'mz-cursor';
  c.style.cssText = 'position:fixed;left:0;top:0;width:18px;height:18px;margin:-9px 0 0 -9px;border-radius:50%;'
    + 'background:rgba(20,20,20,.35);border:2px solid rgba(255,255,255,.9);z-index:2147483647;pointer-events:none;'
    + 'transition:transform .12s;transform:translate(-100px,-100px)';
  document.body.appendChild(c);
  let x = -100, y = -100, s = 1;
  const draw = () => c.style.transform = `translate(${x}px,${y}px) scale(${s})`;
  addEventListener('mousemove', e => { x = e.clientX; y = e.clientY; draw(); }, true);
  addEventListener('mousedown', () => { s = .7; draw(); }, true);
  addEventListener('mouseup', () => { s = 1; draw(); }, true);
});
"""


@dataclass
class Edit:
    """What the recording becomes: where to look (zoom keys) and which stretches play faster."""

    t0: float = 0.0
    keys: list[tuple[float, tuple[float, float, float, float]]] = field(default_factory=list)
    fast: list[tuple[float, float, float]] = field(default_factory=list)  # (start, end, speed)
    end: float = 0.0


class Director:
    def __init__(self, page: Page) -> None:
        self.page, self.start, self.edit = page, time.monotonic(), Edit()
        self.mouse = (VIEW_W / 2, VIEW_H / 2)

    def now(self) -> float:
        return time.monotonic() - self.start

    def wait(self, s: float) -> None:
        self.page.wait_for_timeout(s * 1000)

    def move(self, loc: Locator, steps: int = 25) -> None:
        b = loc.bounding_box()
        assert b, loc
        x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        self.page.mouse.move(x, y, steps=steps)
        self.mouse = (x, y)

    def click(self, loc: Locator) -> None:
        self.move(loc)
        self.wait(0.25)
        loc.click()

    def look(self, *locs: Locator, pad: float = 24, min_w: float = 560) -> None:
        """Zoom on what these elements cover, from now on."""
        boxes = [loc.bounding_box() for loc in locs]
        x0 = min(b["x"] for b in boxes) - pad
        y0 = min(b["y"] for b in boxes) - pad
        x1 = max(b["x"] + b["width"] for b in boxes) + pad
        y1 = max(b["y"] + b["height"] for b in boxes) + pad
        self.edit.keys.append((self.now(), fit(x0, y0, x1, y1, min_w)))

    def wide(self) -> None:
        self.edit.keys.append((self.now(), (0, 0, VIEW_W, VIEW_H)))


def fit(x0: float, y0: float, x1: float, y1: float, min_w: float) -> tuple[float, float, float, float]:
    """The smallest rectangle with the output's shape that holds the box, inside the window."""
    ratio = OUT_W / OUT_H
    w = max(x1 - x0, (y1 - y0) * ratio, min_w)
    w = min(w, VIEW_W)
    h = w / ratio
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    x = min(max(cx - w / 2, 0), VIEW_W - w)
    y = min(max(cy - h / 2, 0), VIEW_H - h)
    return (x, y, w, h)


def scenario(d: Director) -> None:
    page = d.page
    page.get_by_role("button", name="try it").click()
    d.wait(0.8)
    page.mouse.move(*d.mouse)
    d.edit.t0 = d.now()
    d.wide()
    d.wait(1.2)

    # 1. A crate: every track measured, with what it needs
    d.click(page.get_by_text("Peak time", exact=True).first)
    d.wait(1.2)
    loud = page.locator("thead th").filter(has_text="loudness").first
    status = page.locator("thead th").filter(has_text="status").first
    rows = page.locator("tbody tr")
    d.look(loud, status, rows.first, rows.last)
    d.wait(1.0)
    d.move(rows.nth(1).locator(".mz-ll"))
    d.wait(2.4)
    d.move(rows.nth(0).locator(".mz-ll"))
    d.wait(2.2)
    d.wide()
    d.wait(0.8)

    # 2. Master: each track shows its own progress
    d.click(page.locator("thead input[type=checkbox]").first)
    d.wait(0.6)
    master = page.get_by_role("button", name="Master 5")
    d.click(master)
    d.look(page.locator("thead th").filter(has_text="file").first, status, rows.first, rows.last)
    fast_from = d.now() + 2.5
    page.get_by_text("Mastered 5/5").wait_for(timeout=120_000)
    d.edit.fast.append((fast_from, d.now() - 0.5, 3.0))
    d.wait(1.6)
    d.wide()
    d.click(page.locator("thead input[type=checkbox]").first)  # unselect, for a clean list
    d.wait(0.8)

    # 3. Open a track: listen before and after, with its figures
    d.click(page.get_by_role("button", name="Insanity Circle - Ritual Of Colors", exact=True))
    d.wait(1.0)
    panel = page.locator("tbody tr[data-open] + tr").first
    d.look(rows.filter(has=page.locator("[data-open]")).first, panel)
    d.wait(1.0)
    d.click(panel.get_by_role("button", name="Play the excerpt"))
    d.wait(1.5)
    for name in ("before", "current", "before", "current"):  # "current" is the After button
        d.click(page.locator(f"input[type=radio][value={name}]").first)
        d.wait(1.4)
    d.wait(1.0)
    d.wide()
    d.wait(0.8)

    # 4. File quality: fake 320k, low bitrate, worth re-downloading
    d.click(page.get_by_text("Warm up", exact=True).first)
    d.wait(1.2)
    file_th = page.locator("thead th").filter(has_text="file").first
    d.look(file_th, status, rows.first, rows.last)
    d.wait(1.0)
    d.move(page.get_by_text("fake quality").first)
    d.wait(2.4)
    d.move(page.get_by_text("low quality").first)
    d.wait(2.2)
    d.wide()
    d.wait(0.8)

    # 5. Undo: the original comes back
    d.click(page.get_by_text("Peak time", exact=True).first)
    d.wait(1.0)
    row = rows.filter(has_text="Insanity Circle").first
    d.look(row, status, pad=40)
    d.wait(0.8)
    d.click(page.get_by_role("button", name="Undo mastering: Insanity Circle - Ritual Of Colors"))
    page.get_by_text("Restored 1/1").wait_for(timeout=60_000)
    d.wait(2.0)
    d.wide()
    d.wait(1.5)
    d.edit.end = d.now()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def record(work: Path) -> tuple[Path, Edit]:
    port = free_port()
    # Its own sessions folder: a demo server sweeps away the session folders it didn't make itself
    env = {**os.environ, "MASTERZ_DEMO": "1", "MASTERZ_DEMO_SESSIONS": str(work / "sessions")}
    server = subprocess.Popen(
        ["uv", "run", "masterz", "serve", "--no-open", "--port", str(port)], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url, timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(
                viewport={"width": VIEW_W, "height": VIEW_H}, device_scale_factor=SCALE, color_scheme="light",
                record_video_dir=str(work / "video"), record_video_size={"width": VIEW_W, "height": VIEW_H},  # a bigger size isn't scaled up: grey padding
            )
            ctx.add_init_script(CURSOR_JS)
            page = ctx.new_page()
            d = Director(page)
            page.goto(url)
            page.get_by_role("button", name="try it").wait_for()
            d.start = time.monotonic()  # the video starts about when the page does; t0 trims the rest
            try:
                scenario(d)
            except Exception:
                page.screenshot(path=os.environ.get('MZ_FAIL', '/tmp/masterz-record-fail.png'))
                raise
            page.get_by_text("Peak time", exact=True).first.click()
            close = page.get_by_role("button", name="close")
            if close.count():  # the job bar ("Restored 1/1") isn't part of the picture
                close.first.click()
            page.evaluate("document.getElementById('mz-cursor').style.display = 'none'")  # no fake cursor on the screenshot
            page.wait_for_timeout(800)
            page.screenshot(path=str(OUT / "screenshot.png"))
            video = Path(page.video.path())
            ctx.close()
            browser.close()
        return video, d.edit
    finally:
        server.terminate()


def ease(u: float) -> float:
    u = min(max(u, 0.0), 1.0)
    return u * u * (3 - 2 * u)


def view_at(edit: Edit, t: float) -> tuple[float, float, float, float]:
    rect = edit.keys[0][1]
    for when, target in edit.keys[1:]:
        if t <= when:
            break
        k = ease((t - when) / EASE_S)
        rect = tuple(a + (b - a) * k for a, b in zip(rect, target))
    return rect


def source_times(edit: Edit) -> list[float]:
    """Output frame → recording time, playing the fast stretches faster."""
    times, t = [], edit.t0
    while t < edit.end:
        times.append(t)
        speed = next((s for a, b, s in edit.fast if a <= t < b), 1.0)
        t += speed / FPS
    return times


def render(video: Path, edit: Edit) -> None:
    w, h = VIEW_W * SCALE, VIEW_H * SCALE
    src_fps = 25
    proc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps={src_fps},scale={w}:{h}", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE,
    )
    wanted = source_times(edit)
    frames: list[Image.Image] = []
    i, frame = 0, None
    for t in wanted:
        while i <= int(t * src_fps):
            raw = proc.stdout.read(w * h * 3)
            if len(raw) < w * h * 3:
                break
            frame, i = raw, i + 1
        if frame is None:
            continue
        img = Image.frombuffer("RGB", (w, h), frame)
        x, y, cw, ch = (v * SCALE for v in view_at(edit, t))
        frames.append(img.resize((OUT_W, OUT_H), Image.LANCZOS, box=(x, y, x + cw, y + ch)))
    proc.stdout.close()
    proc.wait()
    frames[0].save(
        OUT / "tour.webp", save_all=True, append_images=frames[1:], duration=int(1000 / FPS), loop=0,
        quality=55, method=6,
    )
    print(f"tour.webp: {len(frames)} frames, {len(frames) / FPS:.1f} s, "
          f"{(OUT / 'tour.webp').stat().st_size / 1e6:.1f} MB")


def main() -> None:
    if not (ROOT / "web" / "dist").exists() or not shutil.which("ffmpeg"):
        sys.exit("Needs web/dist (cd web && npm run build) and ffmpeg.")
    with tempfile.TemporaryDirectory() as tmp:
        video, edit = record(Path(tmp))
        if "--keep" in sys.argv:
            shutil.copy(video, OUT / "raw.webm")
            (OUT / "edit.json").write_text(json.dumps(edit.__dict__))
        render(video, edit)


if __name__ == "__main__":
    main()
