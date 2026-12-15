#!/bin/sh
# Apply the `azure-settings` ConfigMap render.sh wrote, as README.md says it is
# applied, under the field manager that owns it. Where nothing was rendered,
# nothing is applied.
set -eu

: "${WORK_DIR:?is unset or empty}"

if [ ! -e "$WORK_DIR/azure-settings.yaml" ]; then
  echo "settings.sh: no settings were rendered, so none are applied"
  exit 0
fi
kubectl apply --server-side --field-manager=azure-settings --force-conflicts -f "$WORK_DIR/azure-settings.yaml"
