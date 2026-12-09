#!/usr/bin/env bash
# Copy this case's fixture into the empty eval workspace (add_dirs only grants read access).
set -euo pipefail
cp -r "$(dirname "${BASH_SOURCE[0]}")/repo" ./repo
