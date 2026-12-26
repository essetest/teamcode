# TeamCode 켜기: 서버 컨테이너(WSL Docker) → 모델 서버(Windows. 다른 AI 만 쓰면 생략) → 웹 화면
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\settings.ps1"
New-Item -ItemType Directory -Force $StateDir | Out-Null
$health = "http://127.0.0.1:$LlmPort/health"
function Test-Model { try { (Invoke-WebRequest $health -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 } catch { $false } }

cmd /c "docker info >nul 2>nul"
if ($LASTEXITCODE -ne 0) { throw "Docker Desktop 실행 후 다시 시도" }

$other = "다른 AI(Ollama, LM Studio, 클라우드 AI, OpenRouter 등) 사용: WSL에서 $TeamCodeDir/teamcode.sh ai"
wsl.exe -d $Distro -- bash -lc "$TeamCodeDir/teamcode.sh up"
if ($LASTEXITCODE -ne 0) { throw "TeamCode 시작 실패. 확인: WSL에서 $TeamCodeDir/teamcode.sh logs" }
$needed = "$(wsl.exe -d $Distro -- bash -lc "$TeamCodeDir/teamcode.sh admin local-needed")".Trim()

if ($needed -eq "no") { Write-Host "모델 서버: 사용하지 않음 (다른 AI 연결 사용)" }
elseif (Test-Model) { Write-Host "모델 서버: 이미 실행 중" }
else {
    foreach ($f in $Server, $Model) { if (-not (Test-Path $f)) { throw "파일 없음: $f (settings.ps1 확인). $other" } }
    if (Get-NetTCPConnection -State Listen -LocalPort $LlmPort -ErrorAction SilentlyContinue) { throw "$LlmPort 포트를 다른 프로그램이 사용 중. 그 프로그램을 끄거나 설치 매뉴얼 10장대로 포트 변경" }
    $free = [int](nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits | Select-Object -First 1)
    if ($free -lt $NeedMiB) { throw "GPU 메모리 부족: 여유 $free MiB, 필요 $NeedMiB MiB. GPU를 쓰는 다른 프로그램 종료 후 다시 시도. $other" }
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
# 화면 잠금 등으로 클립보드를 쓸 수 없어도 웹 화면은 열기
try {
    wsl.exe -d $Distro -- bash -lc "$TeamCodeDir/teamcode.sh key" | Set-Clipboard
    Write-Host "API 키를 클립보드에 복사함. 웹 화면의 입력창에 Ctrl+V"
} catch { Write-Host "API 키 복사 실패. WSL에서 확인: $TeamCodeDir/teamcode.sh key" }
$WebUrl = "$(wsl.exe -d $Distro -- bash -lc "$TeamCodeDir/teamcode.sh url")".Trim()
Start-Process $WebUrl
