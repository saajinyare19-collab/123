param(
    [string]$Folder = "C:\CustomerFeedbackSync",
    [string]$CloudFolder = "EFOPIC Customer Feedback",
    [ValidateSet("GoogleDrive", "Dropbox", "Both")]
    [string]$Provider = "Both"
)

$rclone = Get-Command rclone -ErrorAction SilentlyContinue
if (-not $rclone) {
    throw "rclone is not installed. Run setup_feedback_sync.ps1 first."
}

$targets = @()
if ($Provider -in @("GoogleDrive", "Both")) { $targets += "gdrive:$CloudFolder" }
if ($Provider -in @("Dropbox", "Both")) { $targets += "dropbox:$CloudFolder" }

foreach ($target in $targets) {
    & rclone copy $Folder $target --create-empty-src-dirs --log-file "$Folder\cloud-sync.log"
    if ($LASTEXITCODE -ne 0) {
        throw "Cloud sync failed for $target"
    }
}
