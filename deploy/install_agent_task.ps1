<#
.SYNOPSIS
  Richtet den Monitoring-Agenten als geplante Aufgabe ein, die beim Systemstart laeuft.
.DESCRIPTION
  Als Administrator ausfuehren. Der Agent startet beim Booten (vor jeder Benutzeranmeldung)
  als SYSTEM und wird bei einem Absturz jede Minute neu gestartet.
  Das API-Token wird als Umgebungsvariable auf Maschinenebene gesetzt (nicht in der INI-Datei).
.EXAMPLE
  .\install_agent_task.ps1 -Python "C:\monitor\venv\Scripts\python.exe" -Config "C:\monitor\client.ini" -Token "geheim"
#>
param(
    [Parameter(Mandatory = $true)][string]$Python,
    [Parameter(Mandatory = $true)][string]$Config,
    [Parameter(Mandatory = $true)][string]$Token,
    [string]$TaskName = "ServerMonitorAgent"
)
$ErrorActionPreference = "Stop"

[Environment]::SetEnvironmentVariable("MONITOR_TOKEN", $Token, "Machine")

$workDir = Split-Path -Parent $Config
$action = New-ScheduledTaskAction -Execute $Python -Argument "-m monitor.client --config `"$Config`"" -WorkingDirectory $workDir
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName $TaskName
Write-Host "Aufgabe '$TaskName' eingerichtet und gestartet."
