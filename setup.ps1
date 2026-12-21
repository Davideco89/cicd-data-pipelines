$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $versionCheck = 'import sys; sys.exit(sys.version_info[:2] != (3, 13))'
    if (-not (Test-Path -LiteralPath '.venv')) {
        $launcher = 'python'
        $options = @()
        if (Get-Command py -CommandType Application -ErrorAction SilentlyContinue) {
            & py -3.13 -c $versionCheck
            if ($LASTEXITCODE -eq 0) {
                $launcher = 'py'
                $options = @('-3.13')
            }
        }
        & $launcher @options -c $versionCheck
        if ($LASTEXITCODE -ne 0) { throw 'Python 3.13 is required.' }
        & $launcher @options -m venv .venv
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }

    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $venvCheck = @'
import sys
from pathlib import Path
if (sys.version_info[:2] != (3, 13) or sys.prefix == sys.base_prefix
        or Path(sys.prefix).resolve() != Path('.venv').resolve()):
    sys.exit('Expected a Python 3.13 virtual environment in .venv.')
'@
    & $python -c $venvCheck
    if ($LASTEXITCODE -ne 0) { throw 'Expected a Python 3.13 virtual environment in .venv.' }
    & $python -m pip install -r requirements-dev.txt -r requirements-dbt.txt
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python -m pip check
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python -m pre_commit install
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
finally {
    Pop-Location
}
