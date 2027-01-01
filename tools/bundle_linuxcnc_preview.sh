#!/usr/bin/env bash
# Assemble a local AXIS runtime from distribution packages without installing
# controller services, loading kernel modules or changing the system Python.
set -euo pipefail
root=$(realpath "$(dirname "$0")/..")
dest=$(realpath -m "${1:-$root/runtime/linuxcnc-preview}")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
if [[ $# -gt 1 ]]; then
    for package in "${@:2}"; do
        dpkg-deb -x "$package" "$work"
    done
else
    (
        cd "$work"
        apt-get download linuxcnc-uspace
        boost=$(dpkg-deb -f linuxcnc-uspace*.deb Depends | grep -oE 'libboost-python[0-9.]+' | head -1)
        apt-get download "$boost"
        for package in *.deb; do dpkg-deb -x "$package" .; done
    )
fi
lib=$work/usr/lib
py=$lib/python3/dist-packages
mkdir -p "$work/package/rs274"
cp -L "$lib"/lib{linuxcncini,linuxcnchal,rs274,pyplugin,tooldata}.so.0     "$lib"/*/libboost_python*.so.* "$py"/gcode*.so "$work/package/"
cp "$py"/rs274/{__init__,interpret}.py "$work/package/rs274/"
sed -n 's/^LINUXCNCVERSION="\([^"]*\)".*/\1/p' "$work/usr/bin/linuxcnc" > "$work/package/VERSION"
cp "$work/usr/share/doc/linuxcnc-uspace/copyright" "$work/package/COPYRIGHT"
LD_LIBRARY_PATH="$work/package" /usr/bin/python3 -B -I -S -c 'import sys; sys.path.insert(0,sys.argv[1]); import gcode,rs274' "$work/package"
if [[ -e $dest ]]; then
    echo "Choose a new destination. $dest already exists." >&2
    exit 1
fi
mkdir -p "$(dirname "$dest")"
mv "$work/package" "$dest"
echo "Prepared LinuxCNC $(cat "$dest/VERSION") in $dest"
