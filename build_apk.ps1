param(
    [string]$BackendUrl = ""
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectDir

$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
if ($BackendUrl) {
    $env:VITE_API_URL = $BackendUrl.TrimEnd("/")
    Write-Host "Building APK baked with cloud backend URL: $env:VITE_API_URL" -ForegroundColor Cyan
} else {
    Remove-Item Env:\VITE_API_URL -ErrorAction SilentlyContinue
    Write-Host "Building APK with default LAN backend URL (configurable in-app)." -ForegroundColor Cyan
}

Push-Location (Join-Path $ProjectDir "frontend")
npm run build
npx cap sync android
(Get-Content "android\app\capacitor.build.gradle") -replace "VERSION_21", "VERSION_17" | Set-Content "android\app\capacitor.build.gradle"

Push-Location "android"
.\gradlew.bat assembleDebug
Pop-Location
Pop-Location

Copy-Item "frontend\android\app\build\outputs\apk\debug\app-debug.apk" "InkCraft-Studio.apk" -Force
Write-Host "Done! Updated APK saved to: $ProjectDir\InkCraft-Studio.apk" -ForegroundColor Green
