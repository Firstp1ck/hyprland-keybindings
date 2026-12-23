#!/usr/bin/env python3
"""Exercise a built AppImage against an isolated Hyprland and Quickshell fixture."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


IMAGE = Path(sys.argv[1]).resolve(strict=True)
CONFIG = 'hl.bind("SUPER + K", hl.dsp.exec_cmd("fixture"), {description = "Fixture"})\n'

with tempfile.TemporaryDirectory(prefix="keybindings-appimage-") as temp:
    root = Path(temp)
    tools = root / "bin"
    config = root / "config"
    main = config / "hypr/hyprland.lua"
    installed = config / "quickshell/keybindings-editor"
    main.parent.mkdir(parents=True)
    main.write_text(CONFIG)
    (root / "original.lua").write_text(CONFIG)
    tools.mkdir()
    (root / "runtime").mkdir(mode=0o700)
    (root / "reload.lua").write_text('''
local rows = {}
hl = {dsp = {exec_cmd = function() return function() end end}}
function hl.bind(keys, action, options)
  rows[#rows + 1] = string.format('{"key":%q,"description":%q}', keys, options.description)
end
function hl.unbind() error("fixture binding should remain unchanged") end
function hl.define_submap() error("unexpected fixture submap") end
dofile(os.getenv("XDG_CONFIG_HOME") .. "/hypr/hyprland.lua")
local output = assert(io.open(os.getenv("HOME") .. "/binds.json", "w"))
output:write("[", table.concat(rows, ","), "]")
output:close()
''')

    (tools / "hyprctl").write_text('''#!/bin/sh
case "$*" in
    reload)
        printf 'reload\\n' >> "$HOME/reloads"
        if [ -f "$HOME/fail-next-reload" ]; then
            rm "$HOME/fail-next-reload"
            if [ ! -f "$XDG_CONFIG_HOME/quickshell/keybindings-editor/launch.py" ] ||
                ! "$FIXTURE_APPIMAGE" --appimage-extract-and-run open || [ -e "$HOME/launches" ]; then
                echo 'Fixture repeat launch started an editor during setup' >&2
                exit 2
            fi
            echo 'Fixture reload failure' >&2
            exit 1
        fi
        lua "$HOME/reload.lua" && printf 'ok\\n'
        ;;
    '-j binds') cat "$HOME/binds.json" ;;
    '-j layers') printf '{}\\n' ;;
    configerrors)
        if [ -f "$HOME/session-unavailable" ]; then
            echo 'Fixture Hyprland session unavailable' >&2
            exit 1
        fi
        ;;
    *) exit 2 ;;
esac
''')
    (tools / "qs").write_text('''#!/bin/sh
set -eu
path="$XDG_CONFIG_HOME/quickshell/keybindings-editor/shell.qml"
if [ "${KEYBINDINGS_FIRST_RUN:-}" = 1 ]; then
    [ "$#" -eq 3 ] && [ "$1" = -p ] && [ "$2" != "$path" ] && [ "$3" = --no-duplicate ] || exit 2
    installer="${2%/*}/install.py"
    python3 -B "$installer" status --mode standalone --first-run
    if [ -f "$HOME/confirm-setup" ]; then
        if failure=$(python3 -B "$installer" install --mode standalone 2>&1); then exit 2; fi
        printf '%s\\n' "$failure"
        case "$failure" in *'Fixture reload failure'*) ;; *) exit 2 ;; esac
        cmp "$HOME/original.lua" "$XDG_CONFIG_HOME/hypr/hyprland.lua"
        [ ! -e "$XDG_DATA_HOME/applications/omarchy-keybindings.desktop" ]
        python3 -B "$installer" install --mode standalone
        exit 42
    fi
    if [ -f "$HOME/repeat-while-prompting" ]; then
        rm "$HOME/repeat-while-prompting"
        duplicate=$("$FIXTURE_APPIMAGE" --appimage-extract-and-run)
        [ -z "$duplicate" ] || exit 2
        case "$APPDIR" in "$TMPDIR"/appimage_extracted_*) ;; *) exit 2 ;; esac
        # Simulate a runtime that removes the shared payload when the second launch exits.
        rm -f "$APPDIR/usr/share/hyprland-keybindings/install.py"
        [ -f "$installer" ] || exit 2
    fi
    exit 0
fi
case "$*" in
    "ipc -p $path show")
        if [ ! -f "$HOME/editor-running" ]; then echo 'No running instances' >&2; exit 1; fi
        ;;
    "ipc -p $path call editor toggle") rm "$HOME/editor-running" ;;
    "-p $path --no-duplicate --daemonize")
        printf '%s\\n' "$path" >> "$HOME/launches"
        touch "$HOME/editor-running"
        ;;
    *) exit 2 ;;
esac
''')
    for tool in tools.iterdir():
        tool.chmod(0o755)

    environment = {
        "HOME": str(root),
        "FIXTURE_APPIMAGE": str(IMAGE),
        "PATH": str(tools) + os.pathsep + os.defpath,
        "XDG_CONFIG_HOME": str(config),
        "XDG_DATA_HOME": str(root / "data"),
        "XDG_RUNTIME_DIR": str(root / "runtime"),
        "XDG_STATE_HOME": str(root / "state"),
        "TMPDIR": temp,
    }

    def run(*command, expected=0):
        result = subprocess.run(command, env=environment, capture_output=True, text=True, timeout=30)
        assert result.returncode == expected, (command, result.returncode, result.stdout, result.stderr)
        return result.stdout + result.stderr

    def app(*args, expected=0):
        return run(str(IMAGE), "--appimage-extract-and-run", *args, expected=expected)

    assert "Usage:" in app("--help")
    run("hyprctl", "reload")
    reloads_before_setup = (root / "reloads").read_bytes()
    (root / "repeat-while-prompting").touch()
    assert json.loads(app())["setupRequired"] is True
    (root / "session-unavailable").touch()
    assert "Fixture Hyprland session unavailable" in app("open", expected=1)
    (root / "session-unavailable").unlink()
    assert main.read_text() == CONFIG
    assert not installed.exists()
    assert not any((root / directory).exists() for directory in ("state", "data", "launches"))
    assert not (config / "hypr/keybindings-editor").exists()
    assert not list(root.glob("keybindings-setup-*"))
    assert (root / "reloads").read_bytes() == reloads_before_setup

    (root / "confirm-setup").touch()
    (root / "fail-next-reload").touch()
    setup = app("open")
    assert "Original configuration restored and reloaded." in setup
    assert '"shortcuts_unchanged": true' in setup
    assert (root / "reloads").read_bytes() == reloads_before_setup + b"reload\n" * 3
    assert (root / "launches").read_text().splitlines() == [str(installed / "shell.qml")]
    assert not list(root.glob("keybindings-setup-*"))
    assert (installed / "bridge.lua").is_file()
    settings = (config / "hypr/keybindings-editor/overrides.lua").read_bytes()
    run("hyprctl", "reload")
    catalog = json.loads(run("python3", "-B", str(installed / "backend.py"), "list"))
    assert [row["keys"] for row in catalog["rows"]] == ["SUPER + K"]
    app()
    assert (root / "launches").read_text().splitlines() == [str(installed / "shell.qml")]
    assert not (root / "editor-running").exists()
    (installed / "Model.js").write_text("// previous packaged version\n")
    assert json.loads(app("update"))["saved_state_unchanged"]
    assert (installed / "Model.js").read_text() != "// previous packaged version\n"
    app("uninstall")
    assert main.read_text() == CONFIG
    assert not (root / "data/applications/omarchy-keybindings.desktop").exists()
    assert (config / "hypr/keybindings-editor/overrides.lua").read_bytes() == settings
    assert json.loads(app("install"))["shortcuts_unchanged"]

print("AppImage first-open preflight, cancel, repeat launch, rollback, handoff, install, update, and detach passed")
