#!/usr/bin/env python3
"""Open only this editor's Quickshell configuration; never control another shell."""
import argparse
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
# shell.qml uses this exit code only after a verified first-run install.
FIRST_RUN_INSTALLED = 42


def open_appimage(launcher, environment):
    runtime = Path(environment.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    lock_path = runtime / "hyprland-keybindings-launch.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        command = [sys.executable, "-B", str(launcher)]
        if launcher.is_file():
            os.execv(sys.executable, command)

        with tempfile.TemporaryDirectory(prefix="keybindings-setup-") as temp:
            source = ROOT
            if image := environment.get("APPIMAGE"):
                # Extract-and-run invocations can delete each other's shared extraction.
                extracted = subprocess.run([image, "--appimage-extract"], cwd=temp,
                                           env=environment, stdout=subprocess.DEVNULL, timeout=15)
                if extracted.returncode:
                    raise RuntimeError("Could not extract keybinding editor setup from the AppImage.")
                source = Path(temp) / "squashfs-root/usr/share/hyprland-keybindings"
            environment["KEYBINDINGS_FIRST_RUN"] = "1"
            result = subprocess.run(["qs", "-p", str(source / "shell.qml"), "--no-duplicate"], env=environment)
        if result.returncode == FIRST_RUN_INSTALLED:
            os.execv(sys.executable, [*command, "--ensure-open"])
        if result.returncode:
            raise RuntimeError("Quickshell could not open keybinding editor setup.")
        return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--close", action="store_true", help="close only if no drafts or operation are pending")
    actions.add_argument("--appimage", type=Path, help=argparse.SUPPRESS)
    actions.add_argument("--ensure-open", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not shutil.which("qs"):
        raise RuntimeError("Quickshell is required. Install it before opening the editor.")
    selector = ["-p", str(ROOT / "shell.qml")]
    environment = os.environ.copy()
    for name in ("QS_CONFIG_NAME", "QS_CONFIG_PATH", "QS_MANIFEST", "KEYBINDINGS_FIRST_RUN"):
        environment.pop(name, None)
    if args.appimage:
        return open_appimage(args.appimage, environment)
    # Discovery distinguishes an absent instance from an IPC error in a live one.
    probe = subprocess.run(["qs", "ipc", *selector, "show"], env=environment, capture_output=True, text=True, timeout=5)
    if probe.returncode == 0:
        if args.ensure_open:
            return 0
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
