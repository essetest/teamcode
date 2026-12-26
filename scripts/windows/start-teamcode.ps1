# TeamCode 켜기: 모델 서버(Windows) → 서버 컨테이너(WSL Docker) → 웹 화면
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\settings.ps1"
New-Item -ItemType Directory -Force $StateDir | Out-Null
$health = "http://127.0.0.1:$LlmPort/health"
function Test-Model { try { (Invoke-WebRequest $health -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 } catch { $false } }

cmd /c "docker info >nul 2>nul"
if ($LASTEXITCODE -ne 0) { throw "Docker Desktop 실행 후 다시 시도" }

if (Test-Model) { Write-Host "모델 서버: 이미 실행 중" }
else {
    foreach ($f in $Server, $Model) { if (-not (Test-Path $f)) { throw "파일 없음: $f (settings.ps1 확인)" } }
    $free = [int](nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits | Select-Object -First 1)
    if ($free -lt $NeedMiB) { throw "GPU 메모리 부족: 여유 $free MiB, 필요 $NeedMiB MiB. GPU를 쓰는 다른 프로그램 종료 후 다시 시도" }
    $env:PATH = "$CudaDll;$env:PATH"
    $a = "-m `"$Model`" --alias base --host 127.0.0.1 --port $LlmPort -ngl 99 --jinja -c $Context -np 1"
    $p = Start-Process $Server $a -WindowStyle Hidden -PassThru -RedirectStandardOutput "$StateDir\llama.out.log" -RedirectStandardError "$StateDir\llama.err.log"
    $p.Id | Set-Content "$StateDir\llama.pid"
    Write-Host "모델 적재 중" -NoNewline
    for ($i = 0; -not (Test-Model); $i++) {
        if ($p.HasExited -or $i -gt 150) { throw "모델 서버 시작 실패. 로그: $StateDir\llama.err.log" }
        Write-Host "." -NoNewline; Start-Sleep 2
    }
    Write-Host " 완료"
}
wsl.exe -d $Distro -- bash -lc "$TeamCodeDir/teamcode.sh up"
if ($LASTEXITCODE -ne 0) { throw "TeamCode 시작 실패. 확인: WSL에서 ~/teamcode/teamcode.sh logs" }
wsl.exe -d $Distro -- bash -lc "$TeamCodeDir/teamcode.sh key" | Set-Clipboard
Write-Host "API 키를 클립보드에 복사함. 웹 화면의 입력창에 Ctrl+V"
$WebUrl = "$(wsl.exe -d $Distro -- bash -lc "$TeamCodeDir/teamcode.sh url")".Trim()
Start-Process $WebUrl
