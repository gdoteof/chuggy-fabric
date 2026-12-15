#!/bin/sh
# Render the `azure-settings` ConfigMap from the outputs apply.sh wrote, with
# cluster/aks/settings.py, into $WORK_DIR/azure-settings.yaml for settings.sh.
# Where apply.sh wrote none, nothing is rendered. Runs where python3 is, as
# settings.sh runs where kubectl is.
set -eu

: "${WORK_DIR:?is unset or empty}"

if [ ! -e "$WORK_DIR/outputs.json" ]; then
  echo "render.sh: no outputs were written, so no settings are rendered"
  exit 0
fi
python3 -I "$(dirname "$0")/../settings.py" <"$WORK_DIR/outputs.json" >"$WORK_DIR/azure-settings.yaml.partial"
mv "$WORK_DIR/azure-settings.yaml.partial" "$WORK_DIR/azure-settings.yaml"
echo "render.sh: the settings are rendered"
