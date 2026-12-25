"""Optional, read-only code animatic. Never part of an accepted take or a model input."""
import math
import re

from board import board as load_board, fingerprint, read


# The manifest describes the render, never paths to open or serve.
FILES = {"url": "preview.mp4", "master": "master.mp4", "source": "source.zip", "timing": "timing.csv"}
THUMBNAILS = {"stills": ".jpg", "starts": "-in.jpg", "ends": "-out.jpg"}


def story_key(story):
    """Hash the editable script without artwork filenames. Leave the script untouched."""
    script = story.copy()
    if "assets" in script:
        script["assets"] = [{k: v for k, v in asset.items() if k != "ref"} for asset in script["assets"]]
    return fingerprint(script)


def regular(path):
    return path.is_file() and path.resolve() == path and path.stat().st_size > 0


def read_manifest(folder):
    path = folder / "manifest.json"
    if not regular(path) or path.stat().st_size > 32768 or not regular(folder / FILES["url"]):
        return None
    data = read(path)
    if not isinstance(data, dict):
        return None
    label, version = data.get("label"), data.get("version")
    fps, seconds = data.get("fps"), data.get("seconds")
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 120:
        return None
    if not isinstance(version, str) or not re.fullmatch("[a-f0-9]{64}", version):
        return None
    if type(fps) is not int or fps <= 0 or type(seconds) not in (int, float) or seconds <= 0 or not math.isfinite(seconds):
        return None
    return data


def allow_thumbnail(root, name):
    """A stale tab must not keep using the old pictures. Skip hashing all PNGs for every JPEG."""
    match = re.fullmatch(r"S([0-9]{2})(-in|-out)?\.jpg", name)
    if not match:
        return False
    manifest = read_manifest(root / "animatic")
    if not manifest:
        return False
    if "storyKey" in manifest:
        story = read(root / "story.json")
        shots = story["shots"]
        return (1 <= int(match[1]) <= len(shots) and manifest["seconds"] == sum(s["seconds"] for s in shots)
                and manifest["storyKey"] == story_key(story))
    board = load_board(root, True)
    return (1 <= int(match[1]) <= len(board["shots"]) and manifest["seconds"] == board["seconds"]
            and manifest["version"] == board["version"])


def describe(root, board, location=str):
    """Use local paths in Harness and same-origin media links on the web."""
    folder = root / "animatic"
    try:
        data = read_manifest(folder)
        if not data:
            return None
        label, version = data["label"], data["version"]
        fps, seconds = data["fps"], data["seconds"]
        links = {key: location(folder / name) if regular(folder / name) else None for key, name in FILES.items()}
        if not links["url"]:
            return None
        # Opt-in renders follow the script across artwork revisions, never across edits.
        matches = (data["storyKey"] == story_key(read(root / "story.json"))
                   if "storyKey" in data else version == board["version"])
        stale = not matches or seconds != board["seconds"]
        for key, suffix in THUMBNAILS.items():
            candidates = (folder / (shot["id"] + suffix) for shot in board["shots"])
            links[key] = [location(file) if not stale and regular(file) else None for file in candidates]
        return dict(**links, label=label.strip(), version=version, fps=fps, seconds=seconds,
                    stale=stale)
    except (OSError, ValueError, OverflowError, RuntimeError):
        # A partial local copy should never keep the project from opening.
        return None
