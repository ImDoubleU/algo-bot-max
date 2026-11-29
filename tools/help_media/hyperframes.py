"""Render help guides from the shared HyperFrames composition."""

import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path
from string import Template

from capture_hyperframes import HEIGHT
from playwright.sync_api import sync_playwright

TEMPLATES = Path(__file__).parent / "templates"
CAPTION_HEIGHT = 80
MOBILE_CAPTION_HEIGHT = 112
ASSET_VERSION = "0.92.15"
READING_BUFFER = 1.5
FPS = 12
# The composition is static after the last GSAP tween settles at 0.40 s.
TRANSITION_FRAMES = 6


def scene_markup(shot, step, index, count):
    width, height = shot["width"], shot["height"]
    rect = shot["rect"]
    left = max(1, rect["x"] - 3)
    top = max(1, rect["y"] - 3)
    right = min(width - 1, rect["x"] + rect["width"] + 3)
    bottom = min(height - 1, rect["y"] + rect["height"] + 3)
    if right <= left or bottom <= top:
        raise ValueError(f"No visible highlight for {shot['path']}")
    target = f"left:{left}px;top:{top}px;width:{right - left}px;height:{bottom - top}px"
    layout = "mobile" if width < height else "desktop"
    caption_class = "caption long-caption" if len(step["text"]) > 164 else "caption"
    return f'''<section class="scene" data-layout="{layout}"
        data-chapter-time="{step["time"]:g}" data-layout-allow-occlusion>
      <div class="scene-content" data-layout-allow-overlap>
        <div class="screen" data-layout-ignore style="width:{width}px">
          <img src="capture-{index}.png" alt="">
          <div class="target" style="{target}" aria-hidden="true"></div>
        </div>
        <footer class="{caption_class}">
          <span class="step">{index} из {count}</span>
          <p>{escape(step["text"])}</p>
        </footer>
      </div>
    </section>'''


def prepare(guide, shots, project, gsap):
    project.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(gsap, project / "gsap.min.js")
    shutil.copyfile(TEMPLATES / "hyperframes.css", project / "guide.css")
    width = max(shot["width"] for shot in shots)
    screen_height = max(shot["height"] for shot in shots)
    if screen_height != HEIGHT:
        raise ValueError(f"Unexpected viewport height for {guide['id']}: {screen_height}")
    height = screen_height + (MOBILE_CAPTION_HEIGHT if width < HEIGHT else CAPTION_HEIGHT)
    timeline = guide["timeline"]
    for index, shot in enumerate(shots, 1):
        shutil.copyfile(shot["path"], project / f"capture-{index}.png")
    scenes = [
        scene_markup(shot, step, index, len(timeline))
        for index, (shot, step) in enumerate(zip(shots, timeline, strict=True), 1)
    ]
    template = Template((TEMPLATES / "hyperframes.html").read_text(encoding="utf-8"))
    (project / "index.html").write_text(
        template.substitute(
            duration=guide["duration"],
            width=width,
            height=height,
            screen_height=screen_height,
            orientation="portrait" if width < HEIGHT else "landscape",
            scenes="\n    ".join(scenes),
        ),
        encoding="utf-8",
    )
    return width, height


def render_frames(browser, project, guide, dimensions, poster):
    width, height = dimensions
    context = browser.new_context(viewport={"width": width, "height": height})
    page = context.new_page()
    try:
        page.goto((project / "index.html").as_uri(), wait_until="load")
        errors = page.evaluate("""async () => {
          await Promise.all([...document.images].map(image => image.decode()));
          await document.fonts.ready;
          return [...document.querySelectorAll('.caption')].flatMap((caption, i) => {
            const text = caption.querySelector('p').getBoundingClientRect();
            const box = caption.getBoundingClientRect();
            return text.bottom > box.bottom - 4 || text.top < box.top + 4
              || text.right > box.right - 4 ? [i + 1] : [];
          });
        }""")
        if errors:
            raise ValueError(f"Clipped caption in {guide['id']}, chapters {errors}")
        frames = ["ffconcat version 1.0"]
        stable = None
        for index, step in enumerate(guide["timeline"]):
            for phase in range(TRANSITION_FRAMES + 1):
                stable = project / f"{index + 1}-{phase}.png"
                page.evaluate(
                    "time => { window.__timelines['help-guide'].seek(time, false); }",
                    step["time"] + phase / FPS,
                )
                page.screenshot(path=str(stable), animations="disabled")
                duration = (
                    1 / FPS
                    if phase < TRANSITION_FRAMES
                    else (step["duration"] - TRANSITION_FRAMES / FPS)
                )
                frames.extend(
                    [
                        f"file '{stable.name}'",
                        f"option framerate {FPS}",
                        f"duration {duration:.9f}",
                    ]
                )
            if not index:
                shutil.copyfile(stable, poster)
        frames += [f"file '{stable.name}'", f"option framerate {FPS}"]
        manifest = project / "frames.ffconcat"
        manifest.write_text("\n".join(frames) + "\n", encoding="utf-8")
        return manifest
    finally:
        context.close()


def encode(manifest, destination, duration):
    import imageio_ffmpeg

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    for quality in (24, 27, 30, 33):
        subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-nostdin",
                "-threads",
                "1",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(manifest),
                "-vf",
                f"fps={FPS}",
                "-threads",
                "2",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                str(quality),
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "-an",
                "-t",
                str(duration),
                str(destination),
            ],
            check=True,
        )
        if destination.stat().st_size < 1_000_000:
            return
    raise ValueError(f"Video exceeds upload budget after encoding: {destination}")


def render_group(jobs, workspace, output, gsap):
    result = {}
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="msedge" if os.name == "nt" else None)
        for guide, shots in jobs:
            key = guide["id"]
            project = workspace / key
            dimensions = prepare(guide, shots, project, gsap)
            manifest = render_frames(browser, project, guide, dimensions, output / f"{key}.png")
            encode(manifest, output / f"{key}.mp4", guide["duration"])
            result[key] = dimensions
            print("RENDERED", key, guide["title"], flush=True)
        browser.close()
    return result


def render_guides(jobs, workspace, output, gsap, workers):
    groups = [jobs[i::workers] for i in range(workers)]
    dimensions = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(render_group, group, workspace, output, gsap) for group in groups if group
        ]
        for future in futures:
            dimensions.update(future.result())
    return dimensions
