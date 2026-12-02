"""Run native settings cases in separate processes, matching the product lifecycle."""

from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("scenario", [
    "test_ownership_and_reorder_apply_only_after_save",
    "test_cancel_discards_changes",
    "test_duplicate_does_not_remove_existing_ownership",
    "test_hotspot_editor_validates_before_accepting",
    "test_invalid_interval_does_not_save",
    "test_external_changes_are_preserved",
    "test_import_export_through_settings_widgets",
    "test_password_export_reads_saved_keys_and_keeps_sender_state",
    "test_cancel_export_never_reads_saved_credentials",
    "test_missing_password_does_not_write_partial_export",
])
def test_native_settings_flow(scenario: str) -> None:
    cases = Path(__file__).with_name("settings_ui_cases.py")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(cases), "-k", scenario],
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
