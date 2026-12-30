param(
    [Parameter(Mandatory)][string]$Source,
    [Parameter(Mandatory)][string]$Tag,
    [Parameter(Mandatory)][string]$Sha,
    [string]$Target = "x86_64-pc-windows-msvc"
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$sourcePath = (Resolve-Path -LiteralPath $Source).Path
& python -B "$PSScriptRoot/verify.py" $sourcePath $Tag $Sha
$versionConfig = Join-Path ([System.IO.Path]::GetTempPath()) ("hm-version-" + [guid]::NewGuid() + ".json")
Push-Location $sourcePath
try {
    $env:SQLX_OFFLINE = 'true'
    Remove-Item Env:HM_LAUNCH_CURSEFORGE_KEY_FILE -ErrorAction SilentlyContinue
    $env:CARGO_NET_GIT_FETCH_WITH_CLI = 'true'
    $env:CARGO_PROFILE_RELEASE_LTO = 'thin'
    $env:CARGO_PROFILE_RELEASE_CODEGEN_UNITS = '16'
    $env:TURBO_TELEMETRY_DISABLED = '1'
    $env:CI = 'true'
    $env:COREPACK_ENABLE_DOWNLOAD_PROMPT = '0'
    $env:COREPACK_ENABLE_AUTO_PIN = '0'
    $urls = @('MODRINTH_URL','MODRINTH_API_BASE_URL','SHARED_INSTANCES_API_BASE_URL',
        'MODRINTH_ARCHON_BASE_URL','MODRINTH_API_URL','MODRINTH_API_URL_V3',
        'MODRINTH_SOCKET_URL','MODRINTH_LAUNCHER_META_URL')
    foreach ($line in Get-Content packages/app-lib/.env.prod) {
        if ($line -match '^([A-Z0-9_]+)=((?:https|wss)://[a-z0-9.-]+\.modrinth\.com/(?:v[23]/)?|https://modrinth\.com/)$') {
            if ($Matches[1] -in $urls) {
                [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
                $urls = $urls -ne $Matches[1]
            }
        }
    }
    if ($urls.Count -ne 0) { throw 'Missing public production URLs' }
    $pin = (Get-Content rust-toolchain.toml | Select-String '^channel = "([0-9]+\.[0-9]+\.[0-9]+)"$')
    if ($pin.Count -ne 1) { throw 'Expected an exact Rust toolchain pin' }
    $rust = $pin.Matches[0].Groups[1].Value
    rustup toolchain install $rust --profile default --target $Target
    $env:RUSTUP_TOOLCHAIN = $rust
    rustc --version
    cargo fmt --all --check
    cargo metadata --format-version 1 --locked --no-deps | Out-Null
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
    $arch = if ($Target -eq "aarch64-pc-windows-msvc") { "arm64" } else { "x64" }
    $msvc = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if (-not $msvc -or -not (Get-Item "$msvc/VC/Tools/MSVC/*/bin/Hostx64/$arch/cl.exe") -or
        -not (Get-Item "${env:ProgramFiles(x86)}/Windows Kits/10/Lib/*/um/$arch/kernel32.lib")) {
        throw 'Missing Windows $arch compiler or SDK'
    }
    java -version
    corepack enable
    $manager = (Get-Content package.json -Raw | ConvertFrom-Json).packageManager
    if ($manager -notmatch '^pnpm@([0-9]+\.[0-9]+\.[0-9]+)$') { throw 'Expected exact pnpm version' }
    $expectedPnpm = $Matches[1]
    if ((corepack pnpm --version) -ne $expectedPnpm) { throw 'Unexpected pnpm version' }
    corepack pnpm install --frozen-lockfile --ignore-scripts
    node "$PSScriptRoot/test-appearance.mjs" $sourcePath
    node "$PSScriptRoot/test-provider.mjs" $sourcePath
    if ($Target -eq "x86_64-pc-windows-msvc") {
        cargo test --locked --release --target $Target -p theseus --lib --features tauri curseforge
        # Tauri codegen needs frontendDist even for tests. Keep the final app build last.
        corepack pnpm turbo run build --filter=@modrinth/app-frontend
        cargo test --locked --release --target $Target -p theseus_gui panels::tests
    }
    $version = & python -B -c "import sys; sys.path.insert(0,sys.argv[1]); from prepare import windows_version; print(windows_version(sys.argv[2]))" $PSScriptRoot $Tag
    @{ version = $version } | ConvertTo-Json -Compress | Set-Content -LiteralPath $versionConfig -Encoding utf8NoBOM
    corepack pnpm --filter=@modrinth/app run tauri build --config $versionConfig --target $Target --bundles nsis -- --locked
    git diff --exit-code
    & python -B "$PSScriptRoot/verify.py" $sourcePath $Tag $Sha --output --target $Target
} finally {
    Remove-Item -LiteralPath $versionConfig -ErrorAction SilentlyContinue
    Pop-Location
}
