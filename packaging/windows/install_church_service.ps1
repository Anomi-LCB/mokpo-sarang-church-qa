<#
.SYNOPSIS
  Registers or removes LEXIA always-on server startup task in Windows Task Scheduler.
.EXAMPLE
  .\install_church_service.ps1 -Action Install
  .\install_church_service.ps1 -Action Uninstall
#>
param(
  [ValidateSet("Install", "Uninstall")]
  [string]$Action = "Install",
  [int]$Port = 17865
)

$TaskName = "LEXIA-Church-Server"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"

if ($Action -eq "Uninstall") {
  if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Removed scheduled task: $TaskName"
  } else {
    Write-Host "Task not found: $TaskName"
  }
  exit 0
}

if (-not (Test-Path $PythonExe)) {
  throw "Python venv not found at $PythonExe"
}

$Arguments = "-X utf8 -m uvicorn server.main:create_app --factory --host 127.0.0.1 --port $Port"
$ActionObj = New-ScheduledTaskAction -Execute $PythonExe -Argument $Arguments -WorkingDirectory $RepoRoot
$TriggerObj = New-ScheduledTaskTrigger -AtLogOn
$SettingsObj = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName $TaskName -Action $ActionObj -Trigger $TriggerObj -Settings $SettingsObj -Force | Out-Null
Write-Host "Installed '$TaskName' pointing to $RepoRoot (port $Port)."
Write-Host "Start now: Start-ScheduledTask -TaskName '$TaskName'"
