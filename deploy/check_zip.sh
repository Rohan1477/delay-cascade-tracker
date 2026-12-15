#!/usr/bin/env bash
# Run deploy/build/lambda.zip in AWS's own Lambda image, locally in Docker, and call every
# endpoint the way a function URL would. Creates nothing in AWS.
set -euo pipefail
cd "$(dirname "$0")/.."

ZIP=deploy/build/lambda.zip
UNZIPPED=deploy/build/unzipped
PORT=9123
NAME=cascade-zip-check

[ -f "$ZIP" ] || { echo "No $ZIP. Run: deploy/build_zip.sh" >&2; exit 1; }
rm -rf "$UNZIPPED" && mkdir -p "$UNZIPPED" && unzip -q "$ZIP" -d "$UNZIPPED"

# Read-only, like the real Lambda file system.
docker run --rm -d --name "$NAME" --platform linux/amd64 -p "127.0.0.1:$PORT:8080" \
  -v "$PWD/$UNZIPPED:/var/task:ro" public.ecr.aws/lambda/python:3.12 \
  api.lambda_handler.handler > /dev/null
trap 'docker stop "$NAME" > /dev/null' EXIT

.venv/bin/python deploy/call_lambda.py "http://127.0.0.1:$PORT"
