#!/usr/bin/env bash
# Builds dist/kysona-m600.pyz: a single executable file containing the app and its data.
set -euo pipefail

project_dir="$(cd "$(dirname "$0")" && pwd)"
staging="$(mktemp -d)"
trap 'rm -rf "$staging"' EXIT

cp -r "$project_dir/kysona" "$staging/kysona"
find "$staging" -name "__pycache__" -type d -prune -exec rm -rf {} +

printf 'import sys\nfrom kysona.app import main\nsys.exit(main())\n' > "$staging/__main__.py"

mkdir -p "$project_dir/dist"
python3 -m zipapp "$staging" \
    --python "/usr/bin/env python3" \
    --compress \
    --output "$project_dir/dist/kysona-m600.pyz"

echo "Built $project_dir/dist/kysona-m600.pyz"
