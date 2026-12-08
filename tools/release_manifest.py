"""Fingerprint the deployable files of a Git revision or a release directory."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "app", "alembic", "alembic.ini", "pyproject.toml",
    "requirements-prod.txt", "requirements-games.txt",
)
TEXT_EXTENSIONS = {".css", ".js", ".html", ".json", ".py", ".txt", ".toml", ".ini", ".svg", ".vtt"}


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def fingerprint(name: str, content: bytes) -> dict[str, int | str]:
    if PurePosixPath(name).suffix in TEXT_EXTENSIONS:
        content = content.replace(b"\r\n", b"\n")
    return {"size": len(content), "sha256": hashlib.sha256(content).hexdigest()}


def build(revision: str) -> dict:
    commit = git("rev-parse", "--verify", f"{revision}^{{commit}}").decode().strip()
    files = git("ls-tree", "-r", "--name-only", "-z", commit, "--", *SOURCES)
    return {
        "commit": commit,
        "files": {
            name: fingerprint(name, git("show", f"{commit}:{name}"))
            for name in files.decode("utf-8").split("\0")
            if name and not name.startswith("app/cli/") and not name.endswith("/.gitkeep")
        },
    }


def check(manifest: dict, directory: Path) -> list[str]:
    root = directory.resolve(strict=True)
    differences = []
    for name, expected in manifest["files"].items():
        relative = PurePosixPath(name)
        path = (root / relative).resolve()
        if relative.is_absolute() or not path.is_relative_to(root):
            raise ValueError(f"Path outside the deployment directory: {name}")
        if not path.is_file():
            differences.append(f"missing {name}")
        elif fingerprint(name, path.read_bytes()) != expected:
            differences.append(f"changed {name}")
    return differences


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("revision")
    create.add_argument("manifest", type=Path)
    verify = commands.add_parser("verify")
    verify.add_argument("manifest", type=Path)
    verify.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.command == "create":
        args.manifest.write_text(json.dumps(build(args.revision), indent=2) + "\n", encoding="utf-8")
        return
    data = json.loads(args.manifest.read_text(encoding="utf-8"))
    differences = check(data, args.directory)
    if differences:
        raise SystemExit("\n".join(differences))
    print(f"{data['commit']}: {len(data['files'])} files match")


if __name__ == "__main__":
    main()
