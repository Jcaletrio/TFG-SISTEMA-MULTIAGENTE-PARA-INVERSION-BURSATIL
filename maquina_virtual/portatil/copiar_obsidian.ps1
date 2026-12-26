# Copia en tu portátil, en solo lectura, las notas de Obsidian del Sistema 2 (tesis y memoria de los agentes).
# Las descarga del contenedor «obsidian» de la cuenta de almacenamiento (la VM lo actualiza cada mañana) y marca cada
# archivo como de solo lectura, para que no edites por error una nota que es un registro del sistema.
# Coste: céntimos (unos pocos MB descargados). La VM puede estar apagada.
# Uso:  .\maquina_virtual\portatil\copiar_obsidian.ps1 -Cuenta sttfg2xxxx [-Destino "$HOME\Obsidian\TFG Sistema 2"]
param(
    [Parameter(Mandatory = $true)][string]$Cuenta,
    [string]$Destino = "$HOME\Obsidian\TFG Sistema 2"
)
$ErrorActionPreference = "Stop"
az account show --query user.name -o tsv | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Inicia sesión en Azure primero: az login" }
New-Item -ItemType Directory -Force -Path $Destino | Out-Null
# Quita el atributo de solo lectura para poder actualizar, descarga y vuelve a ponerlo
Get-ChildItem -Path $Destino -Recurse -File -ErrorAction SilentlyContinue | ForEach-Object { $_.IsReadOnly = $false }
az storage blob download-batch --auth-mode login --account-name $Cuenta --source obsidian --destination $Destino --overwrite --only-show-errors | Out-Null
if ($LASTEXITCODE -ne 0) { throw "No se pudo descargar (¿rol Storage Blob Data Reader en la cuenta?)" }
$n = 0
Get-ChildItem -Path $Destino -Recurse -File | ForEach-Object { $_.IsReadOnly = $true; $n++ }
Write-Host "Copiadas $n notas en $Destino (solo lectura). Ábrelo en Obsidian como bóveda."
