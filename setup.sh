#!/usr/bin/env bash
set -euo pipefail
CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ ! -e .venv ]]; then
    python_bin="${PYTHON_BIN:-python3.13}"
    "$python_bin" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 13))' || {
        echo "Set PYTHON_BIN to a Python 3.13 executable." >&2
        exit 1
    }
    "$python_bin" -m venv .venv
fi

python=.venv/bin/python
"$python" - <<'PY'
import sys
from pathlib import Path

if (sys.version_info[:2] != (3, 13) or sys.prefix == sys.base_prefix
        or Path(sys.prefix).resolve() != Path(".venv").resolve()):
    sys.exit("Expected a Python 3.13 virtual environment in .venv.")
PY
"$python" -m pip install -r requirements-dev.txt -r requirements-dbt.txt
"$python" -m pip check
"$python" -m pre_commit install
