# VYVY Community-Benchmark (Windows, PowerShell). Nur lokal: kein Netzwerkzugriff, keine Installation, kein Hintergrunddienst.
param([Parameter(Mandatory=$true)][string]$Bench, [Parameter(Mandatory=$true)][string]$Model, [Parameter(Mandatory=$true)][string]$Sha, [Parameter(Mandatory=$true)][string]$Name, [Parameter(Mandatory=$true)][string]$Quant)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Get-Command python -ErrorAction SilentlyContinue)) { Write-Error "Python 3 fehlt"; exit 1 }
$actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $Model).Hash.ToLower()
if ($actual -ne $Sha.ToLower()) { Write-Error "Die Prüfsumme der Modelldatei stimmt nicht. Abbruch."; exit 1 }
$cores = [Environment]::ProcessorCount
python (Join-Path $here "..\run_benchmark.py") --bench $Bench --model $Model --model-name $Name --quantisation $Quant --provider community --runner-type volunteer --threads "1,2,4,$cores" --bandwidth --out (Join-Path $here "result")
Write-Host "Fertig. Ergebnis: $here\result\summary.json (es wurde nichts gesendet)."
