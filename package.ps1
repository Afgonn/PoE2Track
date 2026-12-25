param(
    [ValidatePattern('^[0-9]+\.[0-9]+\.[0-9]+$')]
    [string] $Version = '0.19.0',
    [switch] $PortableOnly
)
$ErrorActionPreference = 'Stop'
$work = Join-Path $PSScriptRoot "build\$Version"
$exe = Join-Path $PSScriptRoot "dist\$Version\PoE2Track\PoE2Track.exe"
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (Get-Process -Name PoE2Track -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }) {
    throw "Close the running PoE2Track $Version before replacing this version."
}
Push-Location -LiteralPath $PSScriptRoot
try {
    $appVersion = & $python -B -c "from app_updates import VERSION; print(VERSION)"
    if ($LASTEXITCODE -ne 0 -or $appVersion -ne $Version) { throw 'Set the same version in app_updates.py and package.ps1' }
    & $python tools\build_icon.py
    if ($LASTEXITCODE -ne 0) { throw 'Icon compilation failed' }
    & $python tools\release_metadata.py $Version
    if ($LASTEXITCODE -ne 0) { throw 'Windows version resource failed' }
    $options = @(
        '--version-file', "$work\version.txt", '--add-data', "$work\licenses:licenses",
        '--specpath', $work, '--workpath', "$work\cache", '--distpath', "$work\stage",
        '--noconfirm', '--onedir', '--windowed', '--noupx', '--name', 'PoE2Track',
        '--icon', "$PSScriptRoot\data\crest.ico",
        '--exclude-module', 'numpy', '--exclude-module', 'winrt', '--exclude-module', 'cv2',
        '--exclude-module', 'scanner',
        '--add-data', "$PSScriptRoot\builds\flash.zip:builds",
        '--add-data', "$PSScriptRoot\builds\bleed.zip:builds",
        '--add-data', "$PSScriptRoot\demo.xml:.",
        '--add-data', "$PSScriptRoot\extension\manifest.json:extension",
        '--add-data', "$PSScriptRoot\extension\select.css:extension",
        '--add-data', "$PSScriptRoot\extension\copy.js:extension",
        '--exclude-module', 'tkinter', '--exclude-module', 'PIL',
        '--exclude-module', 'PySide6.QtNetwork', '--exclude-module', 'PySide6.QtOpenGL',
        '--exclude-module', 'PySide6.QtQml'
    )
    foreach ($asset in (Get-ChildItem -LiteralPath "$PSScriptRoot\data" -File)) {
        if ($asset.Extension -in @('.ico','.svg','.lua','.md','.json','.gz')) {
            $options += @('--add-data', "$($asset.FullName):data")
        }
    }
    $options += @('--add-data', "$PSScriptRoot\data\art:data/art", 'desktop.py')
    & $python -m PyInstaller @options
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }
    & $python tools\publish_release.py $Version
    if ($LASTEXITCODE -ne 0) { throw 'Release installation failed' }
    if (-not $PortableOnly) {
        & $python -B tools\installer.py $Version
        if ($LASTEXITCODE -ne 0) { throw 'Windows Installer build failed' }
    }
} finally {
    Pop-Location
}

