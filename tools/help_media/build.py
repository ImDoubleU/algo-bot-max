"""Build annotated H.264/PNG/WebVTT guides; never operates a signed session."""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from html import escape
from pathlib import Path

from capture import CACHE, ROOT, Capture, write_audit
from capture_hyperframes import WALKTHROUGHS, demo_server
from hyperframes import ASSET_VERSION, READING_BUFFER, render_guides
from playwright.sync_api import sync_playwright
from scenarios import FIXED_TARGETS, TOP, definitions
from screens import SCREENS

HERE = Path(__file__).parent
OUT = ROOT / "app/web/static/miniapp/assets/help/guides"
CATALOG = ROOT / "app/web/static/miniapp/app-help-media-catalog.js"
GSAP = ROOT / ".cache/help-media-runtime/node_modules/gsap/dist/gsap.min.js"
NODE = os.environ.get(
    "HELP_MEDIA_NODE",
    "C:/Users/dibot/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe",
)


def faq():
    return json.loads(
        subprocess.check_output([NODE, str(HERE / "extract_faq.cjs")], cwd=ROOT, encoding="utf-8")
    )


def required(items):
    # The fallback only supports preparing assets before the metadata agent lands.
    explicit = any("video" in item for item in items)
    return [x for x in items if x.get("video") is True or (not explicit and x.get("steps"))]


def audiences(item):
    if "audiences" in item:
        return item["audiences"]
    roles = item.get("roles", [])
    return roles if roles else ["parent", "student", "staff"]


def id_for(question):
    legacy = {TOP[0][4]: "parent", TOP[1][4]: "student", TOP[-1][4]: "connections"}
    return legacy.get(question, "faq-" + hashlib.sha1(question.encode()).hexdigest()[:12])


def timestamp(seconds):
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"


def short_title(text):
    first = re.split(r"[.!?] |: ", text)[0]
    if first.count("«") > first.count("»"):
        first = first.rsplit("«", 1)[0].strip()
    words = first.split()
    if len(words) > 7:
        words = words[:7]
        while words[-1].lower() in {"и", "или", "в", "на", "по", "с", "к", "для", "из"}:
            words.pop()
        first = " ".join(words).rstrip("«,:;") + "..."
        if first.count("«") > first.count("»"):
            first = first.replace("...", "»...")
    return first.rstrip(".")


def captions_for(guide):
    lines = ["WEBVTT", ""]
    for index, step in enumerate(guide["timeline"]):
        lines.extend(
            [
                str(index + 1),
                f"{timestamp(step['time'])} --> {timestamp(step['time'] + step['duration'])}",
                escape(step["text"], quote=False),
                "",
            ]
        )
    return "\n".join(lines)


def chapter_duration(text):
    return min(13, max(5, math.ceil((len(text) / 23 + 1.5) * 4) / 4))


def source_fingerprint():
    fingerprint = hashlib.sha256()
    static = ROOT / "app/web/static/miniapp"
    sources = [
        path for path in sorted(static.glob("*.js")) if path.name != "app-help-media-catalog.js"
    ] + sorted(static.glob("*.css"))
    sources += [
        static / "index.html",
        HERE / "capture.py",
        HERE / "capture_hyperframes.py",
        HERE / "screens.py",
        HERE / "external.py",
        HERE / "assets/parent-invitation.png",
    ]
    sources += sorted((HERE / "templates").glob("*"))
    for source in sources:
        fingerprint.update(str(source.relative_to(ROOT)).encode())
        fingerprint.update(source.read_bytes())
    return fingerprint.hexdigest()


def compile_item(item, definition):
    video_steps = definition.get("video_steps")
    if not video_steps:
        raise ValueError("Missing focused editorial video plan: " + item["question"])
    steps = [step["text"] for step in video_steps]
    shots = [FIXED_TARGETS.get(step["shot"], step["shot"]) for step in video_steps]
    audience = audiences(item)
    family = bool({"parent", "student"} & set(audience))
    support_scene = (
        "supportstaff"
        if not family
        else ("supportstudent" if audience == ["student"] else "support")
    )
    shots = [
        s.replace("support@", support_scene + "@").replace(
            'supportrole@[data-support-role="parent"]', "supportrole@.support-role-picker"
        )
        for s in shots
    ]
    if family:
        staff = [
            s
            for s in shots
            if s.split("@")[0] in SCREENS
            and SCREENS[s.split("@")[0]].role not in ("parent", "student", "public")
        ]
        if staff:
            raise ValueError(f"{item['question']}: family audience contains staff screen: {staff}")
    timeline = []
    time = 0
    for index, (text, shot) in enumerate(zip(steps, shots, strict=True)):
        duration = video_steps[index].get("duration", chapter_duration(text)) + READING_BUFFER
        timeline.append(
            {
                "time": time,
                "duration": duration,
                "title": video_steps[index].get("title") or short_title(text),
                "text": text,
                "shot": shot,
                "action": video_steps[index].get("action", "observe"),
            }
        )
        time += duration
    return {
        "id": id_for(item["question"]),
        "title": item["question"],
        "duration": time,
        "timeline": timeline,
    }


def compile_library(items=None):
    from review import apply_reviews
    from scenario_family import family_definitions

    items = required(faq()) if items is None else items
    plans = definitions()
    plans.update(family_definitions(items))
    reviewed = apply_reviews(items, plans)
    return {item["question"]: compile_item(item, reviewed[item["question"]]) for item in items}


def capture_library(guides, fresh):
    cache_file = CACHE / "shots.json"
    fingerprint = source_fingerprint()
    cached = (
        json.loads(cache_file.read_text(encoding="utf-8"))
        if cache_file.exists() and not fresh
        else {}
    )
    if cached.get("fingerprint") != fingerprint:
        cached = {}
    records = cached.get("records", {})
    walkthroughs = cached.get("walkthroughs", {})
    specs = sorted(
        {
            step["shot"]
            for guide in guides.values()
            if guide["title"] not in WALKTHROUGHS
            for step in guide["timeline"]
        }
    )
    directory = CACHE / "screens"
    directory.mkdir(parents=True, exist_ok=True)
    with demo_server() as base, sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="msedge" if os.name == "nt" else None)
        capture = Capture(browser, base=base, directory=directory)
        for count, spec in enumerate(specs, 1):
            if spec not in records or not Path(records[spec]["path"]).is_file():
                records[spec] = capture.shot(spec)
            if count % 25 == 0 or count == len(specs):
                print(f"Checked source screens {count}/{len(specs)}", flush=True)
        write_audit(capture, [records[spec] for spec in specs])
        capture.close()
        for question, walkthrough in WALKTHROUGHS.items():
            if question not in guides:
                continue
            key = guides[question]["id"]
            if key not in walkthroughs or any(
                not Path(shot["path"]).is_file() for shot in walkthroughs[key]
            ):
                walkthroughs[key] = [
                    dict(shot, path=str(directory / shot["file"]))
                    for shot in walkthrough(browser, base, directory)
                ]
        browser.close()
    cache_file.write_text(
        json.dumps(
            {"fingerprint": fingerprint, "records": records, "walkthroughs": walkthroughs},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    jobs = []
    for question, guide in guides.items():
        timeline = guide["timeline"]
        if question in WALKTHROUGHS:
            shots = walkthroughs[guide["id"]]
            if [shot["text"] for shot in shots] != [step["text"] for step in timeline]:
                raise ValueError(f"Walkthrough script out of sync: {question}")
        else:
            shots = [records[step["shot"]] for step in timeline]
            for shot, step in zip(shots, timeline, strict=True):
                if step["action"] == "click" and not shot["clickable"]:
                    raise ValueError(f"Click target is not a control: {step['shot']}")
        jobs.append((guide, shots))
    return jobs


def write_catalog(guides, dimensions, path):
    catalog = {
        question: {
            "id": guide["id"],
            "title": guide["title"],
            "duration": guide["duration"],
            "assetVersion": ASSET_VERSION,
            "width": dimensions[guide["id"]][0],
            "height": dimensions[guide["id"]][1],
            "steps": [[step["time"], step["title"], step["text"]] for step in guide["timeline"]],
        }
        for question, guide in guides.items()
    }
    top = [
        {"id": key, "label": label, "icon": icon, "audiences": roles, "question": question}
        for key, label, icon, roles, question in TOP
        if question in catalog
    ]
    catalog_json = json.dumps(catalog, ensure_ascii=False, indent=2)
    top_json = json.dumps(top, ensure_ascii=False, indent=2)
    path.write_text(
        "// Generated by tools/help_media/build.py. Do not edit.\n"
        f"const HELP_MEDIA_CATALOG = Object.freeze({catalog_json});\n\n"
        f"const HELP_TOP_GUIDES = Object.freeze({top_json});\n",
        encoding="utf-8",
    )


def publish(guides, dimensions, output):
    catalog_file = output / CATALOG.name
    write_catalog(guides, dimensions, catalog_file)
    assets = [
        output / f"{guide['id']}.{suffix}"
        for guide in guides.values()
        for suffix in ("mp4", "png", "vtt")
    ]
    if any(not path.is_file() or not path.stat().st_size for path in assets):
        raise ValueError("The rendered help library is incomplete")
    OUT.mkdir(parents=True, exist_ok=True)
    for path in assets:
        shutil.copyfile(path, OUT / path.name)
    shutil.copyfile(catalog_file, CATALOG)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate source screens")
    parser.add_argument("--only", help="Question substring or asset ID")
    parser.add_argument("--fresh", action="store_true", help="Ignore cached source screenshots")
    parser.add_argument("--staff-only", action="store_true", help="Render only staff guides")
    parser.add_argument("--gsap", type=Path, default=GSAP, help="Path to gsap.min.js")
    parser.add_argument("--workers", type=int, default=4, help="Parallel rendering workers")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    if not args.check and not args.gsap.is_file():
        parser.error("GSAP is missing. Install it as described in tools/help_media/README.md")
    items = required(faq())
    library = compile_library(items)
    staff = (
        {item["question"] for item in items if not {"parent", "student"} & set(audiences(item))}
        if args.staff_only
        else None
    )
    guides = {
        question: guide
        for question, guide in library.items()
        if (staff is None or question in staff)
        and (not args.only or args.only in question or args.only == guide["id"])
    }
    if not guides:
        parser.error("No walkthrough matched the selection")
    jobs = capture_library(guides, args.fresh)
    if args.check:
        print(f"Validated source screens for {len(jobs)} guides", flush=True)
        return
    output = CACHE / "rendered"
    output.mkdir(parents=True, exist_ok=True)
    dimensions = render_guides(jobs, CACHE / "compositions", output, args.gsap, args.workers)
    for guide in guides.values():
        (output / f"{guide['id']}.vtt").write_text(captions_for(guide), encoding="utf-8")
    if not args.only and not args.staff_only:
        publish(guides, dimensions, output)
        print(f"Updated {len(guides)} guides in the local miniapp", flush=True)
    else:
        print(f"Rendered {len(guides)} guides in {output}", flush=True)


if __name__ == "__main__":
    main()
