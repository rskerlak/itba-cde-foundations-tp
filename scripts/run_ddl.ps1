param(
  [string]$Container = "itba-postgres12",
  [string]$Db        = "yelp",
  [string]$User      = "itba"
)

$repoRoot  = Split-Path -Parent $PSScriptRoot
$sqlDir    = Join-Path $repoRoot "sql"
$insideDir = "/tmp/sql_ddl"

Write-Host "Preparing temp dir inside container: $insideDir"
docker exec $Container sh -lc "rm -rf '$insideDir' && mkdir -p '$insideDir'"

Get-ChildItem -Path $sqlDir -Filter *.sql | Sort-Object Name | ForEach-Object {
  $src = $_.FullName
  $dst = "$insideDir/$($_.Name)"
  Write-Host " - Copying $src -> $dst"
  docker cp "$src" "${Container}:$dst"      # <-- ${Container} evita el error con ':'
  Write-Host " - Running $($_.Name) ..."
  docker exec $Container sh -lc "psql -v ON_ERROR_STOP=1 -U '$User' -d '$Db' -f '$dst'"
}

Write-Host "Cleaning up temp dir..."
docker exec $Container sh -lc "rm -rf '$insideDir'"

Write-Host "Done."

