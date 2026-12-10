#!/usr/bin/env bash
set -eu
PYTHONPATH="$(cd "$(dirname "$0")" && pwd)" python3 -m funny_compiler "$@"
