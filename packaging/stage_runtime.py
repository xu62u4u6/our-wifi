"""Stage the official Python runtime and application without a generated bootloader."""

from __future__ import annotations

import importlib.metadata
from pathlib import Path
import shutil
import sys
import zipfile

import our_wifi


def main() -> None:
    """Copy a relocatable python.org installation and only runtime dependencies."""
    if sys.platform != "win32":
        raise RuntimeError("The Windows installer must be built on Windows")
    destination = Path(__file__).resolve().parent / "runtime"
    base = Path(sys.base_prefix)
    if not (base / "pythonw.exe").exists():
        raise RuntimeError("A complete python.org installation is required")
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir()
    for name in ("DLLs", "Lib", "tcl"):
        shutil.copytree(
            base / name, destination / name,
            ignore=shutil.ignore_patterns("site-packages", "__pycache__", "*.pyc", "*.pyo", "test", "tests"),
        )
    for pattern in ("python*.exe", "python*.dll", "vcruntime*.dll", "LICENSE.txt"):
        for source in base.glob(pattern):
            shutil.copy2(source, destination / source.name)
    packages = destination / "Lib" / "site-packages"
    packages.mkdir()
    for name in ("pillow", "pystray", "six"):
        distribution = importlib.metadata.distribution(name)
        for relative in distribution.files or []:
            if ".." in relative.parts or "__pycache__" in relative.parts or relative.suffix in (".pyc", ".pyo"):
                continue
            source = distribution.locate_file(relative)
            if source.is_file():
                target = packages / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
    shutil.copytree(
        Path(our_wifi.__file__).parent, packages / "our_wifi",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )
    print(f"Staged runtime: {destination}")
    output = destination.parent / "Output"
    output.mkdir(exist_ok=True)
    with zipfile.ZipFile(output / "our-wifi-windows.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for source in sorted(destination.rglob("*")):
            if source.is_file() and "__pycache__" not in source.parts:
                archive.write(source, Path("Runtime") / source.relative_to(destination))
        archive.writestr(
            "start.cmd",
            '@echo off\r\nstart "" "%~dp0Runtime\\pythonw.exe" -m our_wifi %*\r\n',
        )
    print(f"Portable archive: {output / 'our-wifi-windows.zip'}")


if __name__ == "__main__":
    main()
