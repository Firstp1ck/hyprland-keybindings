#!/usr/bin/env python3
"""Run non-mutating unit checks; --qml additionally needs a live Wayland session."""
import argparse
import os
import shutil
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--qml", action="store_true")
args = parser.parse_args()

def run(command, env=None):
    print("+ " + " ".join(command), flush=True)
    subprocess.run(command, cwd=root, env=env, check=True, timeout=60)

run(["python3", "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"])
run(["node", "--test", "tests/test_model.cjs", "tests/test_recorder.cjs"])
run(["luac", "-p", "bridge.lua"])
with tempfile.TemporaryDirectory(prefix="keybindings-lua-") as temp:
    path = Path(temp)
    (path / "config/hypr/keybindings-editor").mkdir(parents=True)
    (path / "state/omarchy-keybindings").mkdir(parents=True)
    (path / "omarchy/default/hypr").mkdir(parents=True)
    run(["lua", "tests/test_bridge.lua", str(root)], env={**os.environ, "XDG_CONFIG_HOME": str(path / "config"), "XDG_STATE_HOME": str(path / "state"), "OMARCHY_PATH": str(path / "omarchy")})
if shutil.which("omarchy"):
    run(["omarchy", "plugin", "validate", "."])
else:
    print("SKIP Omarchy manifest validator: omarchy is not installed", flush=True)
if all(shutil.which("omarchy-plugin-" + name) for name in ("add", "update", "remove")):
    run(["python3", "tests/catalog_cli_smoke.py"])
else:
    print("SKIP Omarchy catalog CLI integration: Omarchy CLI scripts are not installed", flush=True)
if args.qml:
    run(["python3", "tests/search_qml_smoke.py"])
    run(["python3", "tests/scrollbar_qml_smoke.py"])
    run(["python3", "tests/standalone_close_qml.py"])
    run(["python3", "tests/standalone_qml_smoke.py"])
    run(["python3", "tests/qml_smoke.py"])
    run(["python3", "tests/first_open_qml_smoke.py"])
    run(["python3", "tests/keymap_qml_smoke.py"])
    run(["python3", "tests/keymap_process_qml.py"])
print("All requested checks passed.")
