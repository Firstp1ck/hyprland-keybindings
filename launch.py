#!/usr/bin/env python3
"""Open only this editor's Quickshell configuration; never control another shell."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--close", action="store_true", help="close only if no drafts or operation are pending")
    args = parser.parse_args()
    if not shutil.which("qs"):
        raise RuntimeError("Quickshell is required. Install it before opening the editor.")
    selector = ["-p", str(ROOT / "shell.qml")]
    environment = os.environ.copy()
    for name in ("QS_CONFIG_NAME", "QS_CONFIG_PATH", "QS_MANIFEST"):
        environment.pop(name, None)
    # Discovery distinguishes an absent instance from an IPC error in a live one.
    probe = subprocess.run(["qs", "ipc", *selector, "show"], env=environment, capture_output=True, text=True, timeout=5)
    if probe.returncode == 0:
        result = subprocess.run(["qs", "ipc", *selector, "call", "editor", "close" if args.close else "toggle"],
                                env=environment, capture_output=True, text=True, timeout=5)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "Editor IPC failed.")
        if args.close and result.stdout.strip() != "true":
            raise RuntimeError("Save or discard the editor's draft and close it before updating.")
    elif "No running instances" not in probe.stderr + probe.stdout:
        raise RuntimeError(probe.stderr.strip() or probe.stdout.strip() or "Could not check the editor instance.")
    elif not args.close:
        result = subprocess.run(["qs", "-p", str(ROOT / "shell.qml"), "--no-duplicate", "--daemonize"], env=environment, timeout=15)
        if result.returncode:
            raise RuntimeError("Quickshell could not open the keybinding editor.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
