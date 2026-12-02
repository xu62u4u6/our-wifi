# Build and test the Windows application and installer from this checkout.
$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
$uvCandidates = @(
    (Join-Path $env:USERPROFILE '.local\bin\uv.exe'),
    (Get-Command uv -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
)
$uv = $uvCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $uv) { throw 'uv was not found. Run install.ps1 first.' }
$compilerCandidates = @(
    (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'),
    (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
    (Get-Command ISCC -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
)
$compiler = $compilerCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $compiler) { throw 'Inno Setup 6 was not found.' }

Push-Location $project
try {
    & $uv run --locked pytest -q
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
    & $uv run --locked python (Join-Path $PSScriptRoot 'build_icon.py')
    if ($LASTEXITCODE -ne 0) { throw 'Icon build failed.' }
    & $uv run --locked python (Join-Path $PSScriptRoot 'stage_runtime.py')
    if ($LASTEXITCODE -ne 0) { throw 'Runtime staging failed.' }
    $runtimePython = Join-Path $PSScriptRoot 'runtime\python.exe'
    $signature = Get-AuthenticodeSignature $runtimePython
    if ($signature.Status -ne 'Valid') { throw 'The staged Python signature is not valid.' }
    & $runtimePython -B -X utf8 -c "import tkinter, PIL, pystray, our_wifi.settings; print('Runtime imports passed')"
    if ($LASTEXITCODE -ne 0) { throw 'Runtime imports failed.' }
    & $uv run --locked python (Join-Path $PSScriptRoot 'verify_runtime.py')
    if ($LASTEXITCODE -ne 0) { throw 'Runtime privacy checks failed.' }
    & $compiler (Join-Path $PSScriptRoot 'our-wifi.iss')
    if ($LASTEXITCODE -ne 0) { throw 'Installer build failed.' }
    $installer = Join-Path $PSScriptRoot 'Output\our-wifi-setup.exe'
    $checksums = foreach ($name in @('our-wifi-setup.exe', 'our-wifi-windows.zip')) {
        $digest = (Get-FileHash (Join-Path $PSScriptRoot "Output\$name") -Algorithm SHA256).Hash.ToLowerInvariant()
        "$digest  $name"
    }
    $checksums | Set-Content (Join-Path $PSScriptRoot 'Output\SHA256SUMS.txt') -Encoding ascii
    Write-Host "Installer: $installer"
} finally {
    Pop-Location
}
