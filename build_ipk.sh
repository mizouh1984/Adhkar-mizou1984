#!/usr/bin/env bash
set -euo pipefail

PKG="enigma2-plugin-extensions-adhkar-mizou1984"
VER="1.0.7"
if [ -f "version.json" ]; then
  VER="$(python3 -c 'import json; print(json.load(open("version.json"))["version"])')"
fi

OUT_DIR="releases"
WORK_DIR="$(mktemp -d)"
mkdir -p "$OUT_DIR" "$WORK_DIR/control" "$WORK_DIR/data"

cp -r CONTROL/* "$WORK_DIR/control/"
chmod 755 "$WORK_DIR/control/postinst" "$WORK_DIR/control/prerm"
cp -r usr "$WORK_DIR/data/"

# Keep CONTROL/control, __init__.py, and adhkar_data.json versions strictly in sync with version.json
python3 - "$VER" "$WORK_DIR" << 'PY'
import json, os, re, sys
ver, work = sys.argv[1], sys.argv[2]
ctrl = os.path.join(work, "control", "control")
if os.path.exists(ctrl):
    txt = open(ctrl, "r", encoding="utf-8").read()
    txt = re.sub(r"^Version:.*$", f"Version: {ver}", txt, flags=re.M)
    open(ctrl, "w", encoding="utf-8").write(txt)
init_py = os.path.join(work, "data", "usr/lib/enigma2/python/Plugins/Extensions/Adhkar/__init__.py")
if os.path.exists(init_py):
    txt = open(init_py, "r", encoding="utf-8").read()
    txt = re.sub(r'^PLUGIN_VERSIONs*=s*["'][^"']*["']', f'PLUGIN_VERSION = "{ver}"', txt, flags=re.M)
    open(init_py, "w", encoding="utf-8").write(txt)
data_json = os.path.join(work, "data", "usr/lib/enigma2/python/Plugins/Extensions/Adhkar/adhkar_data.json")
if os.path.exists(data_json):
    payload = json.load(open(data_json, "r", encoding="utf-8"))
    if isinstance(payload, dict):
        payload["version"] = ver
        json.dump(payload, open(data_json, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
PY

echo "2.0" > "$WORK_DIR/debian-binary"
tar --owner=0 --group=0 -czf "$WORK_DIR/control.tar.gz" -C "$WORK_DIR/control" .
tar --owner=0 --group=0 -czf "$WORK_DIR/data.tar.gz" -C "$WORK_DIR/data" .

OUT_IPK="$OUT_DIR/${PKG}_${VER}_all.ipk"
rm -f "$OUT_IPK"
(cd "$WORK_DIR" && ar rcs "../$(basename "$OUT_IPK")" debian-binary control.tar.gz data.tar.gz)
mv "$WORK_DIR/../$(basename "$OUT_IPK")" "$OUT_IPK"
rm -rf "$WORK_DIR"

echo "Built: $OUT_IPK"
