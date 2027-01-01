$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$ft="$HOME/Downloads/freqtrade-stable/freqtrade-stable"
$py="$ft/.bt/scripts/python.exe"
$env:OMP_NUM_THREADS="2"
$env:PYTHONPATH="$PSScriptRoot/old;$ft;$(Split-Path $PSScriptRoot)"
& $py prepare.py
if ($LASTEXITCODE) {throw 'Model failed'}
$env:PYTHONPATH="$ft;$(Split-Path $PSScriptRoot)"
& $py check.py
if ($LASTEXITCODE) {throw 'Backtest failed'}
& $py report.py
if ($LASTEXITCODE) {throw 'Comparison failed'}
