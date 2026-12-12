param(
  [string[]]$Component = @()
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
  if ($Component.Count -gt 0) {
    & node scripts/verify-component.mjs @Component
  } else {
    & node scripts/verify-repo.mjs --all
  }
  exit $LASTEXITCODE
} finally {
  Pop-Location
}
