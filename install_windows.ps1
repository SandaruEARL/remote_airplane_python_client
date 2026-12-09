$ErrorActionPreference = "Stop"
$src  = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:LOCALAPPDATA "AirplaneRemote"

function Find-Pythonw {
    $c = Get-Command pythonw.exe -ErrorAction SilentlyContinue
    if ($c -and $c.Source -notlike "*WindowsApps*") { return $c.Source }
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        try {
            $p = (& py -3 -c "import sys;print(sys.executable.replace('python.exe','pythonw.exe'))").Trim()
            if ($p -and (Test-Path $p)) { return $p }
        } catch {}
    }
    $f = Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\pythonw.exe" -ErrorAction SilentlyContinue |
         Sort-Object FullName -Descending | Select-Object -First 1
    if ($f) { return $f.FullName }
    return $null
}

$pw = Find-Pythonw
if (-not $pw) {
    Write-Host "Python not found - installing Python 3.12 with winget..."
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    $env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
    $pw = Find-Pythonw
}
if (-not $pw) { throw "Python install failed. Install Python from https://www.python.org/downloads/ (tick 'Add to PATH' and keep tcl/tk), then run this again." }
Write-Host "Using $pw"

New-Item -ItemType Directory -Force -Path $dest | Out-Null
Copy-Item "$src\airplane_client.py" $dest -Force
$ico = Join-Path $dest "airplane-remote.ico"
if (Test-Path "$src\airplane-remote.ico") { Copy-Item "$src\airplane-remote.ico" $ico -Force }

$ws = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))) {
    $lnk = $ws.CreateShortcut((Join-Path $dir "Airplane Remote.lnk"))
    $lnk.TargetPath       = $pw
    $lnk.Arguments        = '"' + (Join-Path $dest "airplane_client.py") + '"'
    $lnk.WorkingDirectory = $dest
    if (Test-Path $ico) { $lnk.IconLocation = $ico }
    $lnk.Save()
}
Write-Host "Done. 'Airplane Remote' is on your Desktop and in the Start menu."
