"""Reject local configuration, bytecode and build-machine paths before release."""

from __future__ import annotations

import json
from pathlib import Path


def verify_runtime(root: Path, private_roots: list[Path]) -> None:
    """Raise when staged files contain private state or local directory names."""
    if not root.is_dir():
        raise ValueError("Staged runtime directory does not exist")
    markers = []
    for directory in private_roots:
        values = {str(directory), directory.as_posix(), directory.as_uri()}
        values.update(
            json.dumps(value, ensure_ascii=ascii_only)[1:-1]
            for value in tuple(values) for ascii_only in (True, False)
        )
        for value in values:
            markers.extend((value.encode("utf-8").lower(), value.encode("utf-16le").lower()))
    problems = []
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if "__pycache__" in relative.parts or path.suffix in (".pyc", ".pyo"):
            problems.append(f"Bytecode cache: {relative}")
        if not path.is_file():
            continue
        if (
            path.name in ("config.toml", "state.json", ".env")
            or path.name.startswith(".env.")
            or path.match("wifi-hotspots*.json")
            or path.suffix == ".log"
        ):
            problems.append(f"Private configuration: {relative}")
        data = path.read_bytes().lower()
        if any(marker in data for marker in markers):
            problems.append(f"Local build path: {relative}")
    if problems:
        raise ValueError("Release privacy checks failed:\n" + "\n".join(problems))


def main() -> None:
    """Check the exact runtime directory consumed by Inno Setup."""
    project = Path(__file__).resolve().parent.parent
    verify_runtime(project / "packaging/runtime", [project, Path.home()])
    print("Runtime privacy checks passed")


if __name__ == "__main__":
    main()
