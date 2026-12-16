$ErrorActionPreference = "Stop"
$src  = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:LOCALAPPDATA "AirplaneRemote"

function Find-Python {
    if (Get-Command py.exe -ErrorAction SilentlyContinue) { return (& py -3 -c "import sys;print(sys.executable)") }
    $c = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($c -and $c.Source -notlike "*WindowsApps*") { return $c.Source }
    $f = Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue |
         Sort-Object FullName -Descending | Select-Object -First 1
    if ($f) { return $f.FullName }
}

$py = Find-Python
if (-not $py) {
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    $py = Find-Python
}
if (-not $py) { throw "Install Python from python.org, then run this again." }

New-Item -ItemType Directory -Force -Path $dest | Out-Null
foreach ($i in "main.py","model.py","controller.py","engine.py","signals.py","services","views","views_tk","requirements.txt","airplane-remote.ico") {
    Copy-Item (Join-Path $src $i) $dest -Recurse -Force
}
& $py -m venv "$dest\venv"
& "$dest\venv\Scripts\python.exe" -m pip install -r "$dest\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw "Package install failed." }

$ws = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))) {
    $lnk = $ws.CreateShortcut((Join-Path $dir "Airplane Remote.lnk"))
    $lnk.TargetPath       = "$dest\venv\Scripts\pythonw.exe"
    $lnk.Arguments        = '"' + "$dest\main.py" + '"'
    $lnk.WorkingDirectory = $dest
    $lnk.IconLocation     = "$dest\airplane-remote.ico"
    $lnk.Save()
}
Write-Host "Done. 'Airplane Remote' is on your Desktop and in the Start menu."
