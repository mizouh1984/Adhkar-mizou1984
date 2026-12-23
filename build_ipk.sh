#!/usr/bin/env bash
set -euo pipefail

PKG="enigma2-plugin-extensions-adhkar-mizou1984"
VER="1.0.1"
if [ -f "version.json" ]; then
  VER="$(python3 -c 'import json; print(json.load(open("version.json"))["version"])')"
fi

OUT_DIR="releases"
WORK_DIR="$(mktemp -d)"
mkdir -p "$OUT_DIR" "$WORK_DIR/control" "$WORK_DIR/data"

cp -r CONTROL/* "$WORK_DIR/control/"
chmod 755 "$WORK_DIR/control/postinst" "$WORK_DIR/control/prerm"
cp -r usr "$WORK_DIR/data/"

echo "2.0" > "$WORK_DIR/debian-binary"
tar --owner=0 --group=0 -czf "$WORK_DIR/control.tar.gz" -C "$WORK_DIR/control" .
tar --owner=0 --group=0 -czf "$WORK_DIR/data.tar.gz" -C "$WORK_DIR/data" .

OUT_IPK="$OUT_DIR/${PKG}_${VER}_all.ipk"
rm -f "$OUT_IPK"
(cd "$WORK_DIR" && ar rcs "../$(basename "$OUT_IPK")" debian-binary control.tar.gz data.tar.gz)
mv "$WORK_DIR/../$(basename "$OUT_IPK")" "$OUT_IPK"
rm -rf "$WORK_DIR"

echo "Built: $OUT_IPK"
