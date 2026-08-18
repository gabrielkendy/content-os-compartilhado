$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$desktop = [Environment]::GetFolderPath('Desktop')
$startup = [Environment]::GetFolderPath('Startup')
$wscript = Join-Path $env:SystemRoot 'System32\wscript.exe'
$openVbs = Join-Path $root 'OPEN-CONTENT-OS.vbs'
$startVbs = Join-Path $root 'START-CONTENT-OS-HIDDEN.vbs'

function New-ContentOsShortcut {
    param([string]$Path, [string]$Script, [string]$Description)
    $ws = New-Object -ComObject WScript.Shell
    $shortcut = $ws.CreateShortcut($Path)
    $shortcut.TargetPath = $wscript
    $shortcut.Arguments = "//B //NoLogo `"$Script`""
    $shortcut.WorkingDirectory = $root
    $shortcut.Description = $Description
    $shortcut.IconLocation = "$env:SystemRoot\System32\shell32.dll,220"
    $shortcut.Save()
}

New-ContentOsShortcut -Path (Join-Path $desktop 'Content OS.lnk') -Script $openVbs -Description 'Abrir o Content OS e reparar o servidor se necessário'
New-ContentOsShortcut -Path (Join-Path $startup 'Content OS.lnk') -Script $startVbs -Description 'Iniciar o Content OS silenciosamente no login'
Remove-Item (Join-Path $startup 'Content OS.vbs') -Force -ErrorAction SilentlyContinue

$taskRun = "`"$wscript`" //B //NoLogo `"$startVbs`""
& schtasks.exe /Create /TN 'Content OS - Watchdog Local' /TR $taskRun /SC MINUTE /MO 5 /F | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Não foi possível registrar o watchdog nativo (código $LASTEXITCODE)." }

Write-Output "Atalho: $(Join-Path $desktop 'Content OS.lnk')"
Write-Output "Inicialização: $(Join-Path $startup 'Content OS.lnk')"
Write-Output 'Watchdog: Content OS - Watchdog Local (a cada 5 minutos)'
