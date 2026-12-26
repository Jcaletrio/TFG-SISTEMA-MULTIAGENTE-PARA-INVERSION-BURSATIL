# Renueva la sesión de Trade Republic desde tu portátil y la guarda en Azure Key Vault (Sistema 2 del TFG).
# Solo humano: pide confirmar el inicio de sesión en la app de Trade Republic. La VM puede estar apagada.
# Uso, en la carpeta del repositorio:  .\trade_republic\renovar_sesion.ps1 -KeyVault https://kv-tfg2.vault.azure.net
param(
    [Parameter(Mandatory = $true)][string]$KeyVault,
    [string]$Python = ".\.venv-tr\Scripts\python.exe"
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path $Python)) { throw "No encuentro $Python. Prepara el entorno: ver trade_republic\LEEME_TRADE_REPUBLIC.md" }
az account show --query user.name -o tsv | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Inicia sesión en Azure primero: az login" }
$env:PYTHONPATH = (Get-Location).Path
& $Python -m trade_republic.tr_lectura renovar --key-vault $KeyVault
if ($LASTEXITCODE -ne 0) { throw "La renovación no terminó bien (código $LASTEXITCODE)" }
& $Python -m trade_republic.tr_lectura estado --key-vault $KeyVault --proxima 07:55
