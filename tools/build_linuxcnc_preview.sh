#!/usr/bin/env bash
# Build only AXIS's offline preview extension and interpreter from LinuxCNC 2.9.
set -euo pipefail
root=$(realpath "${1:?Usage: build_linuxcnc_preview.sh /path/to/linuxcnc [destination]}")
dest=$(realpath -m "${2:-.venv/lib/linuxcnc-preview}")
deps=$(realpath "${LINUXCNC_DEPS:-/usr}")
src=$root/src
version=$(cat "$root/VERSION")
[[ $version == 2.9.* ]] || { echo "Expected LinuxCNC 2.9 sources" >&2; exit 1; }
read -r py arch < <(/usr/bin/python3 -c 'import sys,sysconfig; print("%d.%d"%sys.version_info[:2],sysconfig.get_config_var("MULTIARCH"))')
libs=("$deps"/lib/lib{linuxcncini,pyplugin,linuxcnchal,tooldata}.so.0
      "$deps"/lib/"$arch"/libboost_python"${py/./}".so.*)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
printf '#define EMC2_HOME "/usr"\n#define PACKAGE_VERSION "%s"\n#include "linuxcnc.h"\n' "$version" > config.h
flags=(-fPIC -std=gnu++17 -DULAPI -D_GNU_SOURCE
       -I"$src"/emc/{rs274ngc,nml_intf} -I"$src/emc"
       -I"$deps"/include/{linuxcnc,.,python"$py","$arch"}
       -I"$src"/{emc/tooldata,emc/pythonplugin,emc/ini,hal,rtapi,.} -I.)
printf '%s\0' "$src"/emc/rs274ngc/*.cc | xargs -0 -P "${JOBS:-3}" -n1 g++ "${flags[@]}" -c
mv gcodemodule.o module.obj
g++ -shared -Wl,-soname,librs274.so.0 -o librs274.so.0 ./*.o "${libs[@]}" -l:libpython"$py".so.1.0
g++ -shared -o gcode.so module.obj librs274.so.0
mkdir -p "$dest/rs274"
cp -L gcode.so librs274.so.0 "${libs[@]}" "$root/VERSION" "$dest/"
cp "$root"/lib/python/rs274/{__init__,interpret}.py "$dest/rs274/"
LD_LIBRARY_PATH="$dest" /usr/bin/python3 -I -S -B -c 'import sys; sys.path.insert(0,sys.argv[1]); import gcode,rs274' "$dest"
echo "LinuxCNC $version installed in $dest"
