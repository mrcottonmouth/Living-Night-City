$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Startup = [Environment]::GetFolderPath("Startup")
$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut((Join-Path $Startup "Living Night City AI Services.lnk"))
$Shortcut.TargetPath = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
$Shortcut.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Root\Start Services.ps1`""
$Shortcut.WorkingDirectory = $Root
$Shortcut.Save()
Write-Host "Living Night City AI services will now start when this user signs in." -ForegroundColor Green
Read-Host "Press Enter to close"
