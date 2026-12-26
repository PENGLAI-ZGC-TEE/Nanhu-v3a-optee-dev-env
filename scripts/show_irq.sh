#!/bin/bash
set -e
cd "$(dirname "$0")/.."
source ../nanhu/env.sh
exec python3 -B scripts/irq_showcase.py "$@"
