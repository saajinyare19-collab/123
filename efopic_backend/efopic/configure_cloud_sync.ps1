param(
    [ValidateSet("GoogleDrive", "Dropbox", "Both")]
    [string]$Provider = "Both"
)

$ErrorActionPreference = "Stop"
if (-not (Get-Command rclone -ErrorAction SilentlyContinue)) {
    throw "rclone is not installed. Install it with: winget install Rclone.Rclone"
}

if ($Provider -in @("GoogleDrive", "Both")) {
    Write-Host "Configure Google Drive in the browser..."
    rclone config create gdrive drive
}

if ($Provider -in @("Dropbox", "Both")) {
    Write-Host "Configure Dropbox in the browser..."
    rclone config create dropbox dropbox
}

Write-Host "Cloud remotes configured."
