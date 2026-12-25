#Requires -Version 7.2
# Run in pwsh. A local caller can specify a new directory outside the checkout.
[CmdletBinding()]
param([Parameter(Position = 0)] [string] $Destination)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if (-not $IsWindows -or [Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture -ne 'X64') {
    throw 'Use Windows x64 PowerShell to extract the Csound 7.0.0 double runtime.'
}

if (-not $Destination) {
    $temp = $env:RUNNER_TEMP ?? [IO.Path]::GetTempPath()
    $Destination = Join-Path $temp 'ggsynth-csound-7.0.0-x64'
}
$Destination = [IO.Path]::GetFullPath($Destination, $PWD.ProviderPath)
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..')) + '\'
if ($Destination.StartsWith($repo, [StringComparison]::OrdinalIgnoreCase) -or
    $Destination -match '[;\r\n]' -or (Test-Path -LiteralPath $Destination)) {
    throw "Choose a new directory outside the checkout without semicolons or newlines. Got $Destination"
}

function Expand-VerifiedArchive([string] $Uri, [string] $Name, [string] $Hash) {
    $zip = Join-Path $stage "$Name.zip"
    Invoke-WebRequest -Uri $Uri -OutFile $zip -MaximumRetryCount 3 -RetryIntervalSec 3 -TimeoutSec 120
    $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash
    if ($actual -ne $Hash) {
        throw "SHA-256 mismatch for $Uri (got $actual)"
    }
    Expand-Archive -LiteralPath $zip -DestinationPath (Join-Path $stage $Name)
}

# A private sibling lets Directory.Move publish without replacing an existing engine.
$parent = [IO.Directory]::CreateDirectory((Split-Path -LiteralPath $Destination)).FullName
$stage = Join-Path $parent ('.ggsynth-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $stage | Out-Null
try {
    $engine = 'https://github.com/csound/csound/releases/download/7.0.0/csound-windows-7.0.0.zip'
    Expand-VerifiedArchive $engine 'csound' 'ec90bd6e4d4374158c442712763ab7e43c260c8c610869b7c6c0e5aeedc4f3b0'
    # Innounp 2.71.4 reads the Inno Setup 6.7.0 archive without running the installer.
    $tool = 'https://github.com/jrathlev/InnoUnpacker-Windows-GUI/releases/download/ui_2_2_14/innounp-2.zip'
    Expand-VerifiedArchive $tool 'tool' '078ddb005aa17e669f0b5545980bff92200f7401418174172dca0d75f9e5d8f0'

    $installer = Join-Path $stage 'csound\csound-windows-7.0.0\Csound7-windows_x86_64-7.0.0-7619.exe'
    $runtime = Join-Path $stage 'runtime'
    $files = @('{app}\bin\csound7_64.dll', '{app}\plugins64\*.dll')
    & (Join-Path $stage 'tool\innounp.exe') -x -b -q "-d$runtime" '-c{app}' $installer @files
    if ($LASTEXITCODE -ne 0) { throw "Innounp exited with code $LASTEXITCODE" }
    $dll = Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $runtime 'bin\csound7_64.dll')
    $plugins = Get-ChildItem -LiteralPath (Join-Path $runtime 'plugins64') -Filter '*.dll' -File
    if ($dll.Hash -ne '83128e2d1a1d42d4b0643553daee5709e2ba55145b9f522e8609660faefe96e4' -or
        $plugins.Count -ne 8) {
        throw 'Unexpected Csound DLL or missing plugins.'
    }
    [IO.Directory]::Move($runtime, $Destination)
} finally {
    if ((Resolve-Path -LiteralPath $stage).ProviderPath -eq $stage) {
        Remove-Item -LiteralPath $stage -Recurse -Force
    }
}

$env:GGSYNTH_CSOUND_LIB = Join-Path $Destination 'bin\csound7_64.dll'
$env:OPCODE7DIR64 = Join-Path $Destination 'plugins64'
if ($env:GITHUB_ENV) {
    Add-Content -LiteralPath $env:GITHUB_ENV -Encoding utf8NoBOM -Value @(
        "GGSYNTH_CSOUND_LIB=$env:GGSYNTH_CSOUND_LIB"
        "OPCODE7DIR64=$env:OPCODE7DIR64"
    )
}
Write-Host "Csound 7.0.0 double (x64) extracted to $Destination"
