param(
    [Parameter(Mandatory=$true)][string]$TomcatHome,
    [Parameter(Mandatory=$true)][string]$JavaHome
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$servletApi = Join-Path $TomcatHome 'lib\servlet-api.jar'
$javac = Join-Path $JavaHome 'bin\javac.exe'
$jar = Join-Path $JavaHome 'bin\jar.exe'
foreach ($file in @($servletApi, $javac, $jar)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing build input $file" }
}

& (Join-Path $PSScriptRoot 'Build-Frontend.ps1')
$stage = Join-Path $root "build\war-$([Guid]::NewGuid())"
$destination = Join-Path $root 'dist\war'
$frontend = Join-Path $root 'frontend\react\dist'
$descriptor = Join-Path $root 'deployment\war'
$classes = Join-Path $stage 'WEB-INF\classes'
New-Item -ItemType Directory -Path $classes, (Join-Path $stage 'admin'), $destination -Force | Out-Null
try {
    Copy-Item -LiteralPath (Join-Path $descriptor 'WEB-INF\web.xml') -Destination (Join-Path $stage 'WEB-INF')
    Copy-Item -LiteralPath (Join-Path $frontend 'index.html') -Destination (Join-Path $stage 'WEB-INF')
    Copy-Item -LiteralPath (Join-Path $frontend 'assets') -Destination (Join-Path $stage 'admin') -Recurse
    Copy-Item -LiteralPath (Join-Path $root 'frontend\assets') -Destination (Join-Path $stage 'design-assets') -Recurse
    Copy-Item -LiteralPath (Join-Path $descriptor 'src') -Destination (Join-Path $stage 'WEB-INF') -Recurse
    $source = Join-Path $descriptor 'src\velarora\web\Gateway.java'
    & $javac --release 17 -encoding UTF-8 -classpath $servletApi -d $classes $source
    if ($LASTEXITCODE -ne 0) { throw 'The servlet did not compile.' }
    $archive = Join-Path $destination 'ROOT.war'
    & $jar --create --file $archive -C $stage .
    if ($LASTEXITCODE -ne 0) { throw 'WAR packaging failed.' }
    Write-Host "Built $archive"
} finally {
    $resolvedStage = (Resolve-Path -LiteralPath $stage).Path
    $buildRoot = (Resolve-Path -LiteralPath (Join-Path $root 'build')).Path
    if ($resolvedStage.StartsWith("$buildRoot\", [StringComparison]::OrdinalIgnoreCase)) {
        Remove-Item -LiteralPath $resolvedStage -Recurse -Force
    }
}
