# TeamCode 켜기: 서버 컨테이너(WSL Docker) → 모델 서버(Windows. 다른 AI 만 쓰면 생략) → 웹 화면
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\settings.ps1"
New-Item -ItemType Directory -Force $StateDir | Out-Null
$health = "http://127.0.0.1:$LlmPort/health"
function Test-Model { try { (Invoke-WebRequest $health -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 } catch { $false } }
# Docker·WSL 이 연 포트는 Windows 의 연결 목록에 나오지 않으므로 직접 열어 보고 확인
function Test-PortFree { try { $l = New-Object Net.Sockets.TcpListener ([Net.IPAddress]::Loopback, $LlmPort); $l.Start(); $l.Stop(); $true } catch { $false } }

cmd /c "docker info >nul 2>nul"
if ($LASTEXITCODE -ne 0) { throw (T "Docker Desktop 실행 후 다시 시도" "Start Docker Desktop and try again" "Docker Desktop を起動してからやり直してください") }

$other = (T "다른 AI(Ollama, LM Studio, 클라우드 AI, OpenRouter 등) 사용: WSL에서 $TeamCodeDir/teamcode.sh ai" "To use another AI (Ollama, LM Studio, cloud AI, OpenRouter and so on): $TeamCodeDir/teamcode.sh ai in WSL" "別のAI (Ollama, LM Studio, クラウドAI, OpenRouter など) を使用: WSLで $TeamCodeDir/teamcode.sh ai")
wsl.exe -d $Distro -- bash -lc "$TeamCodeDir/teamcode.sh up"
if ($LASTEXITCODE -ne 0) { throw (T "TeamCode 시작 실패. 확인: WSL에서 $TeamCodeDir/teamcode.sh logs" "TeamCode failed to start. Check: $TeamCodeDir/teamcode.sh logs in WSL" "TeamCodeの起動に失敗。確認: WSLで $TeamCodeDir/teamcode.sh logs") }
$needed = "$(wsl.exe -d $Distro -- bash -lc "$TeamCodeDir/teamcode.sh admin local-needed")".Trim()

if ($needed -eq "no") { Write-Host (T "모델 서버: 사용하지 않음 (다른 AI 연결 사용)" "Model server: not needed (another AI connection is used)" "モデルサーバー: 使用しない (別のAI接続を使用)") }
elseif (Test-Model) { Write-Host (T "모델 서버: 이미 실행 중" "Model server: already running" "モデルサーバー: 既に実行中") }
else {
    foreach ($f in $Server, $Model) { if (-not (Test-Path $f)) { throw (T "파일 없음: $f (settings.ps1 확인). $other" "File not found: $f (check settings.ps1). $other" "ファイルなし: $f (settings.ps1 を確認)。$other") } }
    if ((Get-NetTCPConnection -State Listen -LocalPort $LlmPort -ErrorAction SilentlyContinue) -or -not (Test-PortFree)) { throw (T "$LlmPort 포트를 다른 프로그램이 사용 중. 그 프로그램을 끄거나 설치 매뉴얼 10장대로 포트 변경" "Port $LlmPort is used by another program. Stop it, or change the port as in chapter 10 of the installation manual" "ポート $LlmPort を別のプログラムが使用中です。終了するか、インストールマニュアル10章のとおりにポートを変更してください") }
    $free = [int](nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits | Select-Object -First 1)
    if ($free -lt $NeedMiB) { throw (T "GPU 메모리 부족: 여유 $free MiB, 필요 $NeedMiB MiB. GPU를 쓰는 다른 프로그램 종료 후 다시 시도. $other" "Not enough GPU memory: $free MiB free, $NeedMiB MiB needed. Close other programs that use the GPU and try again. $other" "GPUメモリ不足: 空き $free MiB, 必要 $NeedMiB MiB。GPUを使う別のプログラムを終了してからやり直してください。$other") }
    $env:PATH = "$CudaDll;$env:PATH"
    $a = "-m `"$Model`" --alias base --host 127.0.0.1 --port $LlmPort -ngl 99 --jinja -c $Context -np 1"
    $p = Start-Process $Server $a -WindowStyle Hidden -PassThru -RedirectStandardOutput "$StateDir\llama.out.log" -RedirectStandardError "$StateDir\llama.err.log"
    $p.Id | Set-Content "$StateDir\llama.pid"
    Write-Host (T "모델 적재 중" "Loading the model" "モデルを読み込み中") -NoNewline
    for ($i = 0; -not (Test-Model); $i++) {
        if ($p.HasExited -or $i -gt 150) { throw (T "모델 서버 시작 실패. 로그: $StateDir\llama.err.log" "The model server failed to start. Log: $StateDir\llama.err.log" "モデルサーバーの起動に失敗。ログ: $StateDir\llama.err.log") }
        Write-Host "." -NoNewline; Start-Sleep 2
    }
    Write-Host " OK"
}
# 화면 잠금 등으로 클립보드를 쓸 수 없어도 웹 화면은 열기
try {
    wsl.exe -d $Distro -- bash -lc "$TeamCodeDir/teamcode.sh key" | Set-Clipboard
    Write-Host (T "API 키를 클립보드에 복사함. 웹 화면의 입력창에 Ctrl+V" "The API key is on the clipboard. Press Ctrl+V in the web UI" "APIキーをクリップボードにコピーしました。Web画面の入力欄で Ctrl+V")
} catch { Write-Host (T "API 키 복사 실패. WSL에서 확인: $TeamCodeDir/teamcode.sh key" "Could not copy the API key. See it in WSL: $TeamCodeDir/teamcode.sh key" "APIキーをコピーできませんでした。WSLで確認: $TeamCodeDir/teamcode.sh key") }
$WebUrl = "$(wsl.exe -d $Distro -- bash -lc "$TeamCodeDir/teamcode.sh url")".Trim()
Start-Process $WebUrl
