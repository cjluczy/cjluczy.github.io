# daily-blog.ps1
# 本地每日博客自动生成脚本
# 由 Windows 任务计划程序每天 12:00 触发
# 流程：load secrets -> git pull -> run ai_blog.py -> commit -> push source -> trigger deploy

$ErrorActionPreference = "Continue"

# 防止 Python 在计划任务环境（GBK 控制台）下输出 emoji 时 UnicodeEncodeError
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

$repoDir = "D:\Blog"
$logDir  = "$repoDir\logs"
$dateStr = Get-Date -Format "yyyy-MM-dd"
$timeStr = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
$logFile = "$logDir\daily-$dateStr.log"

if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir | Out-Null }

function Log($msg) {
    $line = "[$(Get-Date -Format 'HH:mm:ss')] $msg"
    Write-Host $line
    Add-Content -Path $logFile -Value $line
}

Log "===== start daily blog ($timeStr) ====="

Set-Location $repoDir

# Load local secrets
$envFile = "$repoDir\.env.local"
if (Test-Path $envFile) {
    Log "loading secrets from: $envFile"
    Get-Content $envFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $idx = $line.IndexOf("=")
            $key = $line.Substring(0, $idx).Trim()
            $val = $line.Substring($idx + 1).Trim()
            Set-Item -Path "env:$key" -Value $val
        }
    }
} else {
    Log "WARN: .env.local not found"
}

Log "git pull --rebase origin source"
git pull --rebase origin source 2>&1 | Add-Content -Path $logFile

Log "running ai_blog.py ..."
python scripts\ai_blog.py 2>&1 | Tee-Object -FilePath $logFile -Append
$pyExit = $LASTEXITCODE
if ($pyExit -ne 0) {
    Log "WARN: ai_blog.py exit code $pyExit (will still try deploy if files exist)"
}

$status = git status --porcelain source/_posts/auto/
if (-not $status) {
    Log "no new articles, skip commit and deploy"
    Log "===== done ====="
    exit 0
}

Log "git add and commit"
git add source/_posts/auto/ 2>&1 | Add-Content -Path $logFile
git commit -m "auto(daily-local): AI blog $dateStr" 2>&1 | Add-Content -Path $logFile

Log "git pull --rebase origin source (before push)"
git pull --rebase origin source 2>&1 | Add-Content -Path $logFile

Log "git push origin source"
$pushOut = git push origin source 2>&1
$pushOut | Add-Content -Path $logFile
if ($LASTEXITCODE -ne 0) {
    Log "ERROR: push failed"
    exit 1
}

# Trigger deploy workflow on GitHub
$hexoToken = $env:HEXO_SECRET
if ($hexoToken) {
    Log "triggering deploy.yml workflow via GitHub API"
    try {
        $headers = @{
            "Authorization" = "Bearer $hexoToken"
            "Accept" = "application/vnd.github+json"
        }
        $body = '{"ref":"source"}'
        $resp = Invoke-RestMethod -Uri "https://api.github.com/repos/cjluczy/cjluczy.github.io/actions/workflows/deploy.yml/dispatches" -Method Post -Headers $headers -Body $body -ContentType "application/json"
        Log "deploy workflow triggered OK"
    } catch {
        Log "WARN: trigger deploy failed: $_"
    }
} else {
    Log "WARN: HEXO_SECRET not set, skip triggering deploy"
}

Log "===== done ====="
