param(
  [switch]$Build,
  [switch]$Fast,
  [int]$Limit = 0,
  [switch]$HostNet,
  [int]$TimeoutSec = 600
)

$repo      = Split-Path -Parent $PSScriptRoot
$compose   = Join-Path $repo "infra\docker-compose.yml"
$dataDir   = Join-Path $repo "data\yelp_dataset"
$outDir    = Join-Path $repo "reports_out"
$pg        = "itba-postgres12"
$db        = "yelp"
$user      = "itba"
$pwd       = "itba123"
$batchSize = 2000

if ($Fast -and $Limit -eq 0) { $Limit = 100000 }

if (!(Test-Path $compose)) { Write-Error "No encuentro $compose"; exit 1 }
if (!(Test-Path $dataDir)) { Write-Error "No encuentro carpeta de datos: $dataDir"; exit 1 }
New-Item -ItemType Directory -Path $outDir -ErrorAction SilentlyContinue | Out-Null

Write-Host "[1/5] Levantando Postgres..."
docker compose -f $compose up -d | Out-Null

Write-Host "[1/5] Esperando HEALTHY..."
for ($i=1; $i -le 60; $i++) {
  $status = (docker inspect -f "{{.State.Health.Status}}" $pg) 2>$null
  if ($status -eq "healthy") { break }
  Write-Host ("  estado: {0} (intento {1})" -f $status,$i)
  Start-Sleep -Seconds 2
}
if ($status -ne "healthy") { Write-Error "Postgres no está healthy"; exit 1 }

Write-Host "[2/5] Aplicando DDLs..."
$inside = "/tmp/sql_ddl"
docker exec $pg sh -lc "rm -rf '$inside' && mkdir -p '$inside'" | Out-Null
Get-ChildItem -Path (Join-Path $repo "sql") -Filter *.sql | Sort-Object Name | ForEach-Object {
  $src = $_.FullName; $dst = "$inside/$($_.Name)"
  Write-Host "  - $($_.Name)"
  docker cp "$src" "${pg}:$dst" | Out-Null
  docker exec $pg sh -lc "psql -v ON_ERROR_STOP=1 -U '$user' -d '$db' -f '$dst'" | Out-Null
}
docker exec $pg sh -lc "rm -rf '$inside'" | Out-Null

if ($Build) {
  Write-Host "[3/5] Construyendo imágenes..."
  docker build -t yelp-loader:latest   (Join-Path $repo "loader")   | Out-Null
  docker build -t yelp-reporter:latest (Join-Path $repo "reporter") | Out-Null
} else {
  Write-Host "[3/5] Saltando build"
}

Write-Host "[4/5] Ejecutando loader..."
if ($HostNet) {
  $dbHost = "host.docker.internal"
  $dbPort = "55432"
  $networkFlag = ""
} else {
  $dbHost = "postgres"
  $dbPort = "5432"
  $networkFlag = "--network infra_default"
}

$limitFlag = ""
if ($Limit -gt 0) { $limitFlag = "--limit $Limit" }

if ($networkFlag) {
  Invoke-Expression "docker run --rm --name yelp-loader $networkFlag -v `"${dataDir}:/data`" -e DB_HOST=$dbHost -e DB_PORT=$dbPort -e DB_NAME=$db -e DB_USER=$user -e DB_PASSWORD=$pwd -e PGOPTIONS=`"-c statement_timeout=$($TimeoutSec*1000)`" yelp-loader:latest python /app/loader.py --data-dir /data --batch-size $batchSize --disable-fk $limitFlag"
} else {
  Invoke-Expression "docker run --rm --name yelp-loader -v `"${dataDir}:/data`" -e DB_HOST=$dbHost -e DB_PORT=$dbPort -e DB_NAME=$db -e DB_USER=$user -e DB_PASSWORD=$pwd -e PGOPTIONS=`"-c statement_timeout=$($TimeoutSec*1000)`" yelp-loader:latest python /app/loader.py --data-dir /data --batch-size $batchSize --disable-fk $limitFlag"
}

Write-Host "[5/5] Ejecutando reporter..."
if ($networkFlag) {
  Invoke-Expression "docker run --rm --name yelp-reporter $networkFlag -v `"${outDir}:/out`" -e DB_HOST=$dbHost -e DB_PORT=$dbPort -e DB_NAME=$db -e DB_USER=$user -e DB_PASSWORD=$pwd -e PGOPTIONS=`"-c statement_timeout=$($TimeoutSec*1000)`" yelp-reporter:latest python /app/report.py --months 12"
} else {
  Invoke-Expression "docker run --rm --name yelp-reporter -v `"${outDir}:/out`" -e DB_HOST=$dbHost -e DB_PORT=$dbPort -e DB_NAME=$db -e DB_USER=$user -e DB_PASSWORD=$pwd -e PGOPTIONS=`"-c statement_timeout=$($TimeoutSec*1000)`" yelp-reporter:latest python /app/report.py --months 12"
}

Write-Host "[OK] End-to-end completo. CSVs en $outDir"