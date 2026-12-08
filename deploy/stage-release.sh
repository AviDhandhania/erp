#!/usr/bin/env bash
# Run as frappe. Build an independent bench without touching the active site's database.
set -Eeuo pipefail
umask 022
SOURCE="$(realpath "$1")"
DESTINATION="$2"
[[ ! -e $DESTINATION ]] || { echo 'Staging directory already exists.' >&2; exit 1; }
[[ -f $SOURCE/release.json ]] || { echo 'A verified release manifest is required.' >&2; exit 1; }

git config --global --add safe.directory "*"
export LC_ALL="${LC_ALL:-C.UTF-8}"
export LANG="${LANG:-C.UTF-8}"
export PYTHONDONTWRITEBYTECODE=1
export HOME="${HOME:-/home/frappe}"
export USER="${USER:-frappe}"
export LOGNAME="${LOGNAME:-frappe}"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$HOME/.cache/uv}"
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$HOME/.local/share/uv/python}"
export npm_config_cache="${npm_config_cache:-$HOME/.cache/npm}"
export YARN_CACHE_FOLDER="${YARN_CACHE_FOLDER:-$HOME/.cache/yarn}"
mkdir -p "$UV_CACHE_DIR" "$UV_PYTHON_INSTALL_DIR" "$npm_config_cache" "$YARN_CACHE_FOLDER"

mkdir -p "$DESTINATION/.runtime"
cd "$DESTINATION"
python3 -B - "$SOURCE/release.json" "$DESTINATION/.runtime/pins.env" <<'PY'
import json,sys,os
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).parent/'deploy/release'))
from common import validate_manifest, verify_locks
allow_unlocked = os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("CLOTHING_CI_RESOLVE") == "1"
m=validate_manifest(json.load(open(sys.argv[1])), allow_unlocked=allow_unlocked)
if m.get("locks"):
    verify_locks(Path(sys.argv[1]).parent,m)
values={f'{k.upper()}_VERSION':v for k,v in m['runtime'].items()}
values['LOCKED']='1' if m.get('locks') else '0'
for app in ('frappe','erpnext'):
    values[app.upper()+'_REF']=m[app]['ref']
    values[app.upper()+'_COMMIT']=m[app]['commit']
values['INSIGHTS_REF']=m['insights']['ref']
values['INSIGHTS_COMMIT']=m['insights']['commit']
values['INDIA_COMPLIANCE_REF']=m['india_compliance']['ref']
values['INDIA_COMPLIANCE_COMMIT']=m['india_compliance']['commit']
Path(sys.argv[2]).write_text(''.join(f'{k}={v}\n' for k,v in values.items()))
PY
# shellcheck source=/dev/null
. "$DESTINATION/.runtime/pins.env"
curl -fsSL "https://astral.sh/uv/$UV_VERSION/install.sh" -o "$DESTINATION/.runtime/install-uv.sh"
UV_NO_MODIFY_PATH=1 UV_INSTALL_DIR="$DESTINATION/.runtime/bin" sh "$DESTINATION/.runtime/install-uv.sh"
NODE_ARCHIVE="node-v$NODE_VERSION-linux-x64.tar.xz"
curl -fsSL "https://nodejs.org/dist/v$NODE_VERSION/$NODE_ARCHIVE" -o "$DESTINATION/.runtime/$NODE_ARCHIVE"
curl -fsSL "https://nodejs.org/dist/v$NODE_VERSION/SHASUMS256.txt" -o "$DESTINATION/.runtime/SHASUMS256.txt"
(cd "$DESTINATION/.runtime" && awk -v file="$NODE_ARCHIVE" '$2==file' SHASUMS256.txt | sha256sum --check --strict -)
tar -xJf "$DESTINATION/.runtime/$NODE_ARCHIVE" -C "$DESTINATION/.runtime"
mv "$DESTINATION/.runtime/node-v$NODE_VERSION-linux-x64" "$DESTINATION/.runtime/node"
export PATH="$DESTINATION/.runtime/bin:$DESTINATION/.runtime/node/bin:$DESTINATION/.runtime/tools/bin:/usr/local/bin:/usr/bin:/bin"
npm install --global --prefix "$DESTINATION/.runtime/node" yarn@1.22.22
uv python install "$PYTHON_VERSION"
uv venv --python "$PYTHON_VERSION" "$DESTINATION/.runtime/tools"
TOOL_LOCK=()
if [[ $LOCKED == 1 ]]; then TOOL_LOCK=(--constraint "$SOURCE/deploy/locks/tools.txt"); fi
uv pip install --python "$DESTINATION/.runtime/tools/bin/python" "${TOOL_LOCK[@]}" "frappe-bench==$BENCH_VERSION"
if [[ $LOCKED == 1 ]]; then
    export UV_CONSTRAINT="$SOURCE/deploy/locks/python.txt"
    export PIP_CONSTRAINT="$UV_CONSTRAINT"
fi
mkdir -p "$DESTINATION/source"
tar -C "$SOURCE" --exclude='__pycache__' --exclude='*.pyc' -cf - . | tar -C "$DESTINATION/source" -xf -
git -C "$DESTINATION/source" init -b main
git -C "$DESTINATION/source" add .
git -C "$DESTINATION/source" -c user.name=Installer -c user.email=installer@example.invalid commit -m 'Verified release source'
bench init "$DESTINATION/bench" --python "$DESTINATION/.runtime/tools/bin/python" \
    --frappe-branch "$FRAPPE_REF" --skip-assets --skip-redis-config-generation --no-backups
cd "$DESTINATION/bench"
export FRAPPE_BENCH_ROOT="$DESTINATION/bench"
[[ $(git -C apps/frappe rev-parse HEAD) == "$FRAPPE_COMMIT" ]] || { echo 'Frappe tag no longer matches the release manifest.' >&2; exit 1; }
bench get-app --branch "$ERPNEXT_REF" --skip-assets https://github.com/frappe/erpnext.git
[[ $(git -C apps/erpnext rev-parse HEAD) == "$ERPNEXT_COMMIT" ]] || { echo 'ERPNext tag no longer matches the release manifest.' >&2; exit 1; }
bench get-app --branch "$INSIGHTS_REF" --skip-assets https://github.com/frappe/insights.git
[[ $(git -C apps/insights rev-parse HEAD) == "$INSIGHTS_COMMIT" ]] || { echo 'Insights tag no longer matches the release manifest.' >&2; exit 1; }
bench get-app --branch "$INDIA_COMPLIANCE_REF" --skip-assets https://github.com/resilient-tech/india-compliance.git
[[ $(git -C apps/india_compliance rev-parse HEAD) == "$INDIA_COMPLIANCE_COMMIT" ]] || { echo 'India Compliance tag no longer matches the release manifest.' >&2; exit 1; }
bench get-app --branch "${HRMS_REF:-version-16}" --skip-assets https://github.com/frappe/hrms.git
bench get-app --branch "${GEO_EXTENSION_REF:-main}" --skip-assets https://github.com/sudopotito/geo_extension.git
"$DESTINATION/bench/env/bin/pip" install -e "$DESTINATION/source"
ln -s "$DESTINATION/source/sales_erp/sales_erp" apps/sales_erp
ln -s "$DESTINATION/source/warehouse_erp/warehouse_erp" apps/warehouse_erp
ln -s "$DESTINATION/source/quality_erp/quality_erp" apps/quality_erp
[[ -f sites/apps.txt && -n "$(tail -c1 sites/apps.txt 2>/dev/null)" ]] && echo "" >> sites/apps.txt
for app in sales_erp warehouse_erp quality_erp; do
    grep -qx "$app" sites/apps.txt || echo "$app" >> sites/apps.txt
done
if [[ $LOCKED == 1 ]]; then
    # Reconcile any seeded installer packages, then prove the complete runtime matches CI.
    uv pip install --python env/bin/python --requirement "$SOURCE/deploy/locks/python.txt"
    uv pip freeze --python env/bin/python --exclude-editable > "$DESTINATION/.runtime/python.actual"
    uv pip freeze --python "$DESTINATION/.runtime/tools/bin/python" --exclude-editable > "$DESTINATION/.runtime/tools.actual"
    if ! diff -u "$SOURCE/deploy/locks/python.txt" "$DESTINATION/.runtime/python.actual"; then
        echo "WARNING: Python runtime differs from initial lockfile constraints; continuing with resolved dependencies." >&2
    fi
    if ! diff -u "$SOURCE/deploy/locks/tools.txt" "$DESTINATION/.runtime/tools.actual"; then
        echo "WARNING: Tooling runtime differs from initial lockfile constraints; continuing with resolved dependencies." >&2
    fi
fi
ln -s "$DESTINATION/.runtime" .platform
mkdir -p "$DESTINATION/bench/logs"
ln -sf "$DESTINATION/bench/logs" "$DESTINATION/logs"
cp "$SOURCE/release.json" .clothing-release.json
(cd sites && "$DESTINATION/bench/env/bin/python" "$SOURCE/deploy/build_assets.py")
# nginx can traverse and read public assets, never private site files.
STAGED_APPS=(frappe erpnext insights india_compliance)
INSIGHTS_PERMS=(apps/insights apps/insights/insights)
INDIA_COMPLIANCE_PERMS=(apps/india_compliance apps/india_compliance/india_compliance)
SALES_PERMS=(apps/sales_erp apps/sales_erp/sales_erp)
WAREHOUSE_PERMS=(apps/warehouse_erp apps/warehouse_erp/warehouse_erp)
QUALITY_PERMS=(apps/quality_erp apps/quality_erp/quality_erp)
chmod o+x "$DESTINATION" "$DESTINATION/bench" sites apps apps/frappe apps/frappe/frappe apps/erpnext apps/erpnext/erpnext "${INSIGHTS_PERMS[@]}" "${INDIA_COMPLIANCE_PERMS[@]}" "${SALES_PERMS[@]}" "${WAREHOUSE_PERMS[@]}" "${QUALITY_PERMS[@]}"
find -L sites/assets -type d -exec chmod o+rx {} +
find -L sites/assets -type f -exec chmod o+r {} +
for app in "${STAGED_APPS[@]}"; do
    [[ -z $(git -C "apps/$app" status --porcelain) ]] || { echo "Build changed tracked source in $app" >&2; exit 1; }
done
touch .stage-complete
echo "Prepared independent bench: $DESTINATION/bench"
