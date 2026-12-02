"""Prevent local state and build-machine paths from entering release payloads."""

import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "verify_runtime", Path(__file__).resolve().parents[1] / "packaging/verify_runtime.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
verify_runtime = module.verify_runtime


@pytest.mark.parametrize("filename", [
    "__pycache__/module.cpython-312.pyc", "module.pyc", "module.pyo",
    "config.toml", "state.json", ".env", ".env.local", "trace.log",
    "wifi-hotspots.json",
])
def test_private_files_are_rejected(tmp_path, filename):
    path = tmp_path / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"synthetic test content")
    with pytest.raises(ValueError):
        verify_runtime(tmp_path, [])


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16le"])
@pytest.mark.parametrize("format", ["raw", "json", "uri"])
def test_build_path_is_rejected_in_text_and_binary_files(tmp_path, encoding, format):
    private = tmp_path / "build-home"
    value = private.as_uri() if format == "uri" else str(private)
    if format == "json":
        value = json.dumps({"directory": value})
    (tmp_path / "resource.bin").write_bytes(value.encode(encoding))
    with pytest.raises(ValueError, match="Local build path"):
        verify_runtime(tmp_path, [private])


def test_clean_runtime_is_accepted(tmp_path):
    (tmp_path / "app.py").write_text('print("hello")', encoding="utf-8")
    verify_runtime(tmp_path, [tmp_path / "build-home"])


def test_missing_runtime_cannot_pass(tmp_path):
    with pytest.raises(ValueError, match="does not exist"):
        verify_runtime(tmp_path / "missing", [])
