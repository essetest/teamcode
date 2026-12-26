# TeamCode 끄기: 이 도구로 켠 프로그램만 종료
. "$PSScriptRoot\settings.ps1"
wsl.exe -d $Distro -- bash -lc "$TeamCodeDir/teamcode.sh down"
$rc = $LASTEXITCODE
$f = "$StateDir\llama.pid"
if ((Test-Path $f) -and (Get-Content $f)) {
    $p = Get-Process -Id (Get-Content $f) -ErrorAction SilentlyContinue
    if ($p -and $p.Path -eq $Server) { Stop-Process $p; Write-Host (T "종료: 모델 서버" "Stopped: model server" "終了: モデルサーバー") }
    Clear-Content $f
}
exit $rc
