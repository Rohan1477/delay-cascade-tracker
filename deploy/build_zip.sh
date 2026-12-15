#!/usr/bin/env bash
# Build deploy/build/lambda.zip: the API, the page, the database and the Linux packages.
# Run from anywhere, after `python -m pipeline`. Creates nothing in AWS.
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON=.venv/bin/python
OUT=deploy/build
PACKAGE=$OUT/package

[ -f data/cascades.db ] || { echo "No data/cascades.db. Run: $PYTHON -m pipeline" >&2; exit 1; }

rm -rf "$OUT"
mkdir -p "$PACKAGE/data"

# Lambda runs Linux, so ask for Linux packages even when building on a Mac.
"$PYTHON" -m pip install --quiet --disable-pip-version-check \
  --platform manylinux2014_x86_64 --python-version 3.12 --only-binary=:all: \
  --target "$PACKAGE" -r api/requirements.txt

mkdir "$PACKAGE/api"
cp api/*.py "$PACKAGE/api/"
cp -R web "$PACKAGE/web"
cp data/cascades.db "$PACKAGE/data/"
find "$PACKAGE" -name __pycache__ -type d -prune -exec rm -rf {} +

(cd "$PACKAGE" && zip -qr ../lambda.zip .)
du -h "$OUT/lambda.zip"   # Lambda accepts up to 50 MB uploaded directly
