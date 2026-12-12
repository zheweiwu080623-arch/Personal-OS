param(
  [string]$RepositoryRoot = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = 'Stop'
& git -C $RepositoryRoot config core.hooksPath .githooks
if ($LASTEXITCODE -ne 0) { throw 'Failed to configure core.hooksPath' }
$guards = @(& git -C $RepositoryRoot config --get core.hooksPath)
if ($guards.Count -ne 1 -or $guards[0] -ne '.githooks') {
  throw 'Git guard installation verification failed'
}
[pscustomobject]@{ hooks_path = '.githooks'; status = 'PASS' } | ConvertTo-Json
