$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectDir

$PythonExe = "C:\Users\Hp\AppData\Local\Programs\Python\Python313\python.exe"
$LogFile = Join-Path $ProjectDir "data\backend_autostart.log"

function Test-Port8000 {
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $iar = $client.BeginConnect("127.0.0.1", 8000, $null, $null)
        $wait = $iar.AsyncWaitHandle.WaitOne(400, $false)
        if ($wait -and $client.Connected) {
            $client.Close()
            return $true
        }
        $client.Close()
    } catch {}
    return $false
}

# Do not start a duplicate instance if port 8000 is already active
if (Test-Port8000) {
    exit 0
}

while ($true) {
    if (-not (Test-Port8000)) {
        $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
        Add-Content -Path $LogFile -Value "[$ts] Starting InkCraft FastAPI backend on 0.0.0.0:8000"
        $proc = Start-Process -FilePath $PythonExe `
            -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000" `
            -WorkingDirectory $ProjectDir `
            -WindowStyle Hidden `
            -PassThru
        $proc.WaitForExit()
    }
    Start-Sleep -Seconds 3
}
