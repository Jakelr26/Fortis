$src = "$env:USERPROFILE\.continue\sessions\*.json"
$rawDest = "docs\ai_logs\raw_sessions"
$mdDest = "docs\ai_logs\markdown"

New-Item -ItemType Directory -Force -Path $rawDest, $mdDest | Out-Null

Get-ChildItem -Path $src -ErrorAction SilentlyContinue | ForEach-Object {
    $data = Get-Content $_.FullName -Raw | ConvertFrom-Json
    $timestamp = $_.LastWriteTime.ToString("yyyy-MM-dd_HH-mm-ss")
    $rawTitle = if ($data.title) { $data.title } else { "session" }
    $safeTitle = ($rawTitle -replace '[\\/:*?"<>|\s]+', '_').Trim('_')
    if ($safeTitle.Length -gt 20) { $safeTitle = $safeTitle.Substring(0, 20).TrimEnd('_') }

    $baseName = "${timestamp}_${safeTitle}"

    # 1. Save timestamped raw JSON copy
    Copy-Item $_.FullName -Destination (Join-Path $rawDest "${baseName}.json") -Force

    # 2. Build and save timestamped Markdown transcript
    $mdLines = @(
        "# Continue Session: $rawTitle",
        "",
        "- **Saved At:** $($_.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'))",
        "- **Session ID:** ``$($_.BaseName)``",
        "",
        "---",
        ""
    )

    foreach ($item in $data.history) {
        $msg = $item.message
        if (-not $msg) { continue }
        $role = if ($msg.role -eq "user") { "User" } else { "Assistant ($($item.model))" }
        $mdLines += "### $role"
        $mdLines += ""
        if ($msg.content -is [string]) {
            $mdLines += $msg.content
        } elseif ($msg.content -is [array]) {
            foreach ($part in $msg.content) {
                if ($part.text) { $mdLines += $part.text }
            }
        }
        $mdLines += ""
        $mdLines += "---"
        $mdLines += ""
    }

    $mdLines -join "`r`n" | Set-Content -Path (Join-Path $mdDest "${baseName}.md") -Encoding UTF8
}

Write-Host "[ok] Exported matching timestamped JSON ($rawDest) and Markdown ($mdDest) sessions"
