param(
    [string]$Folder = "C:\CustomerFeedbackSync",
    [string]$ShareName = "EFOPICFeedback"
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Path $Folder -Force | Out-Null

if (Get-SmbShare -Name $ShareName -ErrorAction SilentlyContinue) {
    Set-SmbShare -Name $ShareName -Path $Folder -Description "EFOPIC customer feedback backup" -Force |
        Out-Null
} else {
    New-SmbShare -Name $ShareName -Path $Folder -FullAccess "Administrators" `
        -ChangeAccess "Authenticated Users" -Description "EFOPIC customer feedback backup" |
        Out-Null
}

Grant-SmbShareAccess -Name $ShareName -AccountName "Authenticated Users" `
    -AccessRight Change -Force | Out-Null

Write-Host "Network share ready: \\$env:COMPUTERNAME\$ShareName"
