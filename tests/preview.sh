#!/bin/bash
# Draws the panel in each state, off screen: preview.sh OUTPUT_DIR
set -e
plugin=$(realpath "$(dirname "$0")/.."); out=$(realpath "$1")
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT; mkdir "$work/config"
for item in "$OMARCHY_PATH"/shell/*; do
  [[ $(basename "$item") == shell.qml ]] || ln -s "$item" "$work/config/"
done
cp "$plugin/tests/preview.qml" "$work/config/shell.qml"
sed -i "s|@PLUGIN@|$plugin|g; s|@OUT@|$out|g" "$work/config/shell.qml"
QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software QT_QPA_PLATFORMTHEME= QT_STYLE_OVERRIDE= \
  timeout 40 quickshell -p "$work/config" --no-color >"$work/log" 2>&1 </dev/null || true
grep -E 'WARN|ERROR|PREVIEW' "$work/log" | grep -vE 'outside of the config folder' || true
