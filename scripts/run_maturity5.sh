#!/usr/bin/env bash
# One-command maturity level 5 public soft-sensor evaluation.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
python3 -m validation.run_eval
python3 tests/test_soft_sensor_validation.py
echo "OK: results at validation/outputs/results.json and ./results.json"
