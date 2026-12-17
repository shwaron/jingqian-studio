$ErrorActionPreference = 'Stop'
$taskName = 'VideoIdeas-Morning-Collect'
$python = Join-Path (Split-Path (Get-Command python.exe).Source) 'pythonw.exe'
if (!(Test-Path -LiteralPath $python)) {throw 'Python runtime is missing'}
$script = Join-Path $PSScriptRoot 'collect.py'
$action = New-ScheduledTaskAction -Execute $python -WorkingDirectory $PSScriptRoot -Argument ('-X utf8 "' + $script + '"')
$trigger = New-ScheduledTaskTrigger -Daily -At '07:40'
$owner = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 8) -MultipleInstances IgnoreNew -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName $taskName -Principal $owner -Action $action -Trigger $trigger -Settings $settings -Description '每天获取视频选题公开榜单，在当前用户的选题中心生成候选池。' | Select-Object TaskName,State
Get-ScheduledTaskInfo -TaskName $taskName | Select-Object TaskName,NextRunTime
