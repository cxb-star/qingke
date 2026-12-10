import pathlib
import subprocess
import sys

import pytest


def test_local_env_contains_no_real_credentials():
    env = pathlib.Path(".env")
    if not env.exists():
        pytest.skip("local .env is not present")
    output = subprocess.check_output(
        [sys.executable, "scripts/secret_scan.py", str(pathlib.Path.cwd())],
        text=True,
    )
    assert output == ""


def test_secret_scanner_rejects_synthetic_credential():
    import scripts.secret_scan as scanner
    synthetic = "sk-" + "a" * 25
    path = type("P", (), {"parts": (), "read_text": lambda self, encoding: synthetic})()
    assert scanner.scan([path])
