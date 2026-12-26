param(
    [Parameter(Mandatory = $true)][string]$SupabaseUrl,
    [Parameter(Mandatory = $true)][string]$SupabaseServiceKey,
    [string]$Folder = "C:\CustomerFeedbackSync",
    [string]$CloudFolder = "EFOPIC Customer Feedback",
    [ValidateSet("GoogleDrive", "Dropbox", "Both")]
    [string]$Provider = "Both"
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Path $Folder -Force | Out-Null

try {
    New-SmbShare -Name "EFOPICFeedback" -Path $Folder -FullAccess "Administrators" `
        -ChangeAccess "Authenticated Users" -Description "EFOPIC customer feedback backup" |
        Out-Null
} catch {
    if (-not (Get-SmbShare -Name "EFOPICFeedback" -ErrorAction SilentlyContinue)) {
        throw
    }
    Grant-SmbShareAccess -Name "EFOPICFeedback" -AccountName "Authenticated Users" `
        -AccessRight Change -Force | Out-Null
}

$envFile = Join-Path $PSScriptRoot "supabase_sync.env"
@"
SUPABASE_URL=$SupabaseUrl
SUPABASE_SERVICE_KEY=$SupabaseServiceKey
SUPABASE_TABLE=feedback
SYNC_FOLDER=$Folder
"@ | Set-Content -LiteralPath $envFile -Encoding UTF8
icacls $envFile /inheritance:r /grant:r "*S-1-5-18:(R,W)" "*S-1-5-32-544:(F)" | Out-Null

$python = (Get-Command python -ErrorAction Stop).Source
$script = Join-Path $PSScriptRoot "supabase_sync.py"
$taskName = "EFOPIC Supabase Feedback Sync"
$action = New-ScheduledTaskAction -Execute $python -Argument "`"$script`"" `
    -WorkingDirectory $PSScriptRoot
$settings = New-ScheduledTaskSettingsSet -Hidden -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" `
    -LogonType S4U -RunLevel Highest

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Settings $settings -Principal $principal -Force | Out-Null

$cloudScript = Join-Path $PSScriptRoot "sync_to_cloud.ps1"
$cloudAction = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$cloudScript`" -Folder `"$Folder`" -CloudFolder `"$CloudFolder`" -Provider `"$Provider`"" `
    -WorkingDirectory $PSScriptRoot
$cloudTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date) `
    -RepetitionInterval (New-TimeSpan -Minutes 5) `
    -RepetitionDuration ([TimeSpan]::MaxValue)
$cloudTaskName = "EFOPIC Feedback Cloud Backup"
Register-ScheduledTask -TaskName $cloudTaskName -Action $cloudAction -Trigger $cloudTrigger `
    -Settings $settings -Principal $principal -Force | Out-Null

Write-Host "Feedback folder: $Folder"
Write-Host "Network share: \\$env:COMPUTERNAME\EFOPICFeedback"
Write-Host "Run 'rclone config' to configure gdrive and dropbox remotes."
