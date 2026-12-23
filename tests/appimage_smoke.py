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
    reload) lua "$HOME/reload.lua" && printf 'ok\\n' ;;
    '-j binds') cat "$HOME/binds.json" ;;
    '-j layers') printf '{}\\n' ;;
    configerrors) ;;
    *) exit 2 ;;
esac
''')
    (tools / "qs").write_text('''#!/bin/sh
path="$XDG_CONFIG_HOME/quickshell/keybindings-editor/shell.qml"
case "$*" in
    "ipc -p $path show") echo 'No running instances' >&2; exit 1 ;;
    "-p $path --no-duplicate --daemonize") printf '%s\\n' "$path" >> "$HOME/launches" ;;
    *) exit 2 ;;
esac
''')
    for tool in tools.iterdir():
        tool.chmod(0o755)

    environment = {
        "HOME": str(root),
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
    assert "with install" in app(expected=1)
    assert main.read_text() == CONFIG
    assert not installed.exists()
    run("hyprctl", "reload")
    assert json.loads(app("install"))["shortcuts_unchanged"]
    assert (installed / "bridge.lua").is_file()
    settings = (config / "hypr/keybindings-editor/overrides.lua").read_bytes()
    run("hyprctl", "reload")
    catalog = json.loads(run("python3", "-B", str(installed / "backend.py"), "list"))
    assert [row["keys"] for row in catalog["rows"]] == ["SUPER + K"]
    app()
    assert (root / "launches").read_text().splitlines() == [str(installed / "shell.qml")]
    (installed / "Model.js").write_text("// previous packaged version\n")
    assert json.loads(app("update"))["saved_state_unchanged"]
    assert (installed / "Model.js").read_text() != "// previous packaged version\n"
    app("uninstall")
    assert main.read_text() == CONFIG
    assert not (root / "data/applications/omarchy-keybindings.desktop").exists()
    assert (config / "hypr/keybindings-editor/overrides.lua").read_bytes() == settings

print("AppImage install, reload, launch, update, and detach passed")
