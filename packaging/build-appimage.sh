#!/usr/bin/env bash
set -euo pipefail

repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
output=${1:?Pass an output directory}
if [[ $(uname -m) != x86_64 ]]; then
    echo 'Build the x86-64 AppImage on an x86-64 host.' >&2
    exit 1
fi
mkdir -p "$output"
output=$(cd -- "$output" && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

download() {
    curl --fail --silent --show-error --location --retry 2 --retry-max-time 120 --max-time 60 \
        "$1" -o "$work/$2"
    (cd "$work"; printf '%s  %s\n' "$3" "$2" | sha256sum --check)
}

runtime_revision=fedfad51acc2860b2916a1eef32ba4a500ff31ef
download https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage \
    appimagetool ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0
download https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64 \
    runtime-x86_64 617aa77314d57c8b8e4fae9c3f0b35af7b30d5529cb69e98f64f92510ed98a46
download "https://codeload.github.com/AppImage/type2-runtime/tar.gz/$runtime_revision" \
    type2-runtime.tar.gz e27ea3c837e9c660e1a9a2993b673ae93bbb53077330efba8654031e302d4e8e
download https://github.com/libfuse/libfuse/releases/download/fuse-3.15.0/fuse-3.15.0.tar.xz \
    fuse-3.15.0.tar.xz 70589cfd5e1cff7ccd6ac91c86c01be340b227285c5e200baa284e401eea2ca0
download https://github.com/vasi/squashfuse/archive/0.5.2.tar.gz \
    squashfuse-0.5.2.tar.gz db0238c5981dabbd80ee09ae15387f390091668ca060a7bc38047912491443d3
chmod +x "$work/appimagetool"

appdir="$work/hyprland-keybindings.AppDir"
source="$appdir/usr/share/hyprland-keybindings"
licenses="$appdir/usr/share/licenses"
mkdir -p "$source" "$licenses"
version=$(cd "$repo" && python3 -B - "$source" <<'PY'
import json
from pathlib import Path
import re
import sys
import install

destination = Path(sys.argv[1])
files = install.payload()
version = json.loads(files["manifest.json"])["version"]
if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
    raise SystemExit(f"Invalid release version: {version}")
for name, data in files.items():
    path = destination / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
print(version)
PY
)

install -m755 "$repo/packaging/AppRun" "$appdir/AppRun"
install -m644 "$repo/packaging/hyprland-keybindings.desktop" "$appdir/"
install -m644 "$repo/icon.svg" "$appdir/hyprland-keybindings.svg"
tar -xOzf "$work/type2-runtime.tar.gz" "type2-runtime-$runtime_revision/LICENSE" > "$licenses/AppImage-runtime.txt"

name="hyprland-keybindings-$version-x86_64.AppImage"
sources="hyprland-keybindings-$version-appimage-runtime-sources.tar.gz"
ARCH=x86_64 "$work/appimagetool" --appimage-extract-and-run --no-appstream \
    --mksquashfs-opt=-processors --mksquashfs-opt=2 \
    --runtime-file "$work/runtime-x86_64" "$appdir" "$work/$name"
tar -C "$work" -czf "$work/$sources" type2-runtime.tar.gz fuse-3.15.0.tar.xz squashfuse-0.5.2.tar.gz
(cd "$work"; sha256sum "$name" > "$name.sha256")
install -m755 "$work/$name" "$output/$name"
install -m644 "$work/$name.sha256" "$work/$sources" "$output/"
