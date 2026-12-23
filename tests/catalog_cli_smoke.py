#!/usr/bin/env python3
"""Exercise installed Omarchy plugin CLI scripts in an isolated home, offline.

Git HTTPS URLs are redirected to a local fixture repository and only the file
transport is permitted. Desktop IPC is replaced by strict fixture commands.
The real Lua bridge loads against mock Hyprland APIs; no shortcut runs.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install as installer

URL = "https://github.com/Firstp1ck/hyprland-keybindings"
SCRIPTS = {name: Path(shutil.which("omarchy-plugin-" + name) or "")
           for name in ("add", "update", "remove", "validate")}
assert all(p.is_file() for p in SCRIPTS.values()), "Installed Omarchy plugin CLI scripts are required"

with tempfile.TemporaryDirectory(prefix="keybindings-catalog-cli-") as temp:
    base = Path(temp)
    home, source, tools, omarchy = [base / n for n in ("home", "upstream", "tools", "omarchy")]
    for directory in (home, source, tools, omarchy / "default/hypr"):
        directory.mkdir(parents=True)
    config, state, data = home / ".config", home / ".local/state", home / ".local/share"
    main = config / "hypr/hyprland.lua"
    main.parent.mkdir(parents=True)
    (config / "omarchy").mkdir()
    (config / "omarchy/shell.json").write_text('{"version":1,"plugins":[]}\n')
    initial_config = '''dofile(os.getenv("OMARCHY_PATH") .. "/default/hypr/bootstrap.lua")
hl.bind("SUPER + K", hl.dsp.exec_cmd("fixture-action-must-not-run"), {description="Fixture"})
'''
    main.write_text(initial_config)
    (omarchy / "default/hypr/bootstrap.lua").write_text('''LIVE = {}
hl = {dsp = {}}
function hl.bind(keys, action, options)
  LIVE[#LIVE+1] = {keys=keys, action=action, options=options or {}}
end
function hl.unbind(keys)
  local retained = {}
  for _, row in ipairs(LIVE) do if row.keys ~= keys then retained[#retained+1] = row end end
  LIVE = retained
end
function hl.define_submap(name, callback) callback() end
function hl.dsp.exec_cmd(command)
  return function() error("A shortcut action must never execute in this test") end
end
''')
    wrapper = base / "reload.lua"
    wrapper.write_text('''dofile(os.getenv("XDG_CONFIG_HOME") .. "/hypr/hyprland.lua")
local encoded = {}
for index, row in ipairs(LIVE) do
  encoded[#encoded+1] = string.format('{"dispatcher":"__lua","arg":%q,"key":%q,"description":%q}',
    tostring(index), row.keys, row.options.description or "")
end
local file = assert(io.open(os.getenv("HOME") .. "/fixture-binds.json", "w"))
file:write("[" .. table.concat(encoded, ",") .. "]"); file:close()
''')
    python = sys.executable
    fixture = tools / "fixture-command"
    fixture.write_text("#!" + python + "\n" + '''import json, os, pathlib, subprocess, sys
name = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
home = pathlib.Path(os.environ["HOME"])
if name == "hyprctl":
    if args == ["reload"]:
        subprocess.run(["lua", os.environ["FIXTURE_LUA"]], check=True, timeout=5)
        print("ok")
    elif args == ["configerrors"]: print("")
    elif args == ["-j", "binds"]: print((home / "fixture-binds.json").read_text())
    elif args == ["-j", "layers"]: print("{}")
    else: raise SystemExit("Unexpected fixture hyprctl command: " + repr(args))
elif name == "omarchy":
    if args[:2] == ["plugin", "validate"]:
        os.execv("/bin/bash", ["bash", os.environ["FIXTURE_VALIDATOR"], *args[2:]])
    elif args in (["plugin", "enable", "firstpick.keybindings"], ["plugin", "disable", "firstpick.keybindings"], ["restart", "shell"]): pass
    else: raise SystemExit("Unexpected fixture Omarchy command: " + repr(args))
elif name == "omarchy-shell":
    if args == ["shell", "listPlugins"]: print('[{"id":"firstpick.keybindings","enabled":false}]')
    elif args == ["shell", "rescanPlugins"]: pass
    else: raise SystemExit("Unexpected fixture shell command: " + repr(args))
elif name == "update-desktop-database": pass
else: raise SystemExit("Unexpected fixture command: " + name)
''')
    fixture.chmod(0o700)
    for name in ("hyprctl", "omarchy", "omarchy-shell", "update-desktop-database", "qs"):
        shutil.copy2(fixture, tools / name)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({"HOME": str(home), "XDG_CONFIG_HOME": str(config), "XDG_STATE_HOME": str(state),
                "XDG_DATA_HOME": str(data), "OMARCHY_PATH": str(omarchy),
                "PATH": str(tools) + os.pathsep + os.environ["PATH"],
                "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_ALLOW_PROTOCOL": "file",
                "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "url." + source.as_uri() + ".insteadOf",
                "GIT_CONFIG_VALUE_0": URL, "GIT_TERMINAL_PROMPT": "0",
                "FIXTURE_LUA": str(wrapper), "FIXTURE_VALIDATOR": str(SCRIPTS["validate"])})

    def run(command, cwd=source, stdin=None):
        result = subprocess.run(command, cwd=cwd, env=env, input=stdin,
                                capture_output=True, text=True, timeout=15)
        if result.returncode:
            raise RuntimeError(f"Command failed: {command}\n{result.stdout}\n{result.stderr}")
        return result.stdout.strip()

    def commit(message):
        run(["git", "add", "."])
        run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
             "commit", "-m", message])
        return run(["git", "rev-parse", "HEAD"])

    for name, raw in installer.payload(ROOT).items():
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        (source / name).write_bytes(raw)
    for name in ("README.md", "preview.png", ".gitignore"):
        shutil.copy2(ROOT / name, source / name)
    run(["git", "init", "-b", "main"])
    initial_commit = commit("Initial fixture")
    run(["hyprctl", "reload"])
    before = json.loads(run(["hyprctl", "-j", "binds"]))
    run(["bash", str(SCRIPTS["add"]), URL, "--yes"])
    destination = config / "omarchy/plugins/firstpick.keybindings"
    assert run(["git", "rev-parse", "HEAD"], destination) == initial_commit
    assert main.read_text() == initial_config, "Catalog add must not set up the loader"
    assert not (config / "hypr/keybindings-editor/overrides.lua").exists()
    fresh_status = json.loads(run([python, "-B", str(destination / "install.py"), "status"]))
    assert fresh_status == {"ok": True, "setupRequired": True}
    assert main.read_text() == initial_config
    assert not (config / "hypr/keybindings-editor").exists(), "Status created settings"
    assert not (destination / "__pycache__").exists(), "Status wrote into the watched plugin directory"
    result = json.loads(run([python, "-B", str(destination / "install.py"), "setup"]))
    assert result["shortcuts_unchanged"] and result["captured"] == 1
    assert json.loads(run(["hyprctl", "-j", "binds"])) == before
    assert run(["git", "status", "--porcelain"], destination) == "", "Setup modified tracked clone files"
    snapshot = json.loads(run([python, str(destination / "backend.py"), "list"]))
    ident = snapshot["rows"][0]["id"]
    snapshot["state"]["overrides"][ident] = {"keys": "SUPER + J"}
    request = {name: snapshot[name] for name in ("revision", "generation", "state")}
    applied = json.loads(run([python, str(destination / "backend.py"), "apply"], stdin=json.dumps(request)))
    assert applied["ok"], applied
    remapped = json.loads(run(["hyprctl", "-j", "binds"]))
    assert remapped[0]["key"] == "SUPER + J"
    settings = config / "hypr/keybindings-editor/overrides.lua"
    saved = settings.read_bytes()
    ready_status = json.loads(run([python, "-B", str(destination / "install.py"), "status"]))
    assert ready_status == {"ok": True, "setupRequired": False}
    assert settings.read_bytes() == saved
    with (source / "README.md").open("a") as file:
        file.write("\nFixture upstream update.\n")
    updated_commit = commit("Update fixture")
    run(["bash", str(SCRIPTS["update"]), "firstpick.keybindings", "--yes"])
    assert run(["git", "rev-parse", "HEAD"], destination) == updated_commit
    run(["hyprctl", "reload"])
    assert json.loads(run(["hyprctl", "-j", "binds"])) == remapped
    assert settings.read_bytes() == saved
    run([python, str(destination / "install.py"), "uninstall"])
    assert main.read_text() == initial_config
    assert json.loads(run(["hyprctl", "-j", "binds"])) == before
    assert settings.read_bytes() == saved
    assert not (data / "applications/omarchy-keybindings.desktop").exists()
    run(["bash", str(SCRIPTS["remove"]), "firstpick.keybindings", "--yes"])
    assert not destination.exists()
    assert settings.read_bytes() == saved
    run(["hyprctl", "reload"])
    assert json.loads(run(["hyprctl", "-j", "binds"])) == before
    print("CATALOG_CLI_SMOKE_OK: offline add -> explicit setup -> real bridge Apply -> Git update -> detach -> remove; saved settings retained")
