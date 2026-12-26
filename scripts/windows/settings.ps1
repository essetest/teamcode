# 실행 설정 기본값. 이 PC 에서만 다른 값(모델 위치 등)은 같은 폴더의 settings.local.ps1 에 기록
$Backend  = "$env:USERPROFILE\.lmstudio\extensions\backends"
$Server   = "$Backend\llama.cpp-win-x86_64-nvidia-cuda12-avx2-2.90.0\llama-server.exe"
$CudaDll  = "$Backend\vendor\win-llama-cuda12-vendor-v2"
$Model    = "$env:USERPROFILE\teamcode\models\Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf"
$LlmPort  = 18080
$Context  = 65536
$NeedMiB  = 18000                                  # 모델 적재에 필요한 GPU 여유 메모리
$Distro   = "Ubuntu"
$TeamCodeDir = "~/teamcode"                      # WSL 안의 설치 폴더 (pc-setup.sh 가 생성)
$StateDir = "$PSScriptRoot\state"               # 실행 번호·로그 보관
if (Test-Path "$PSScriptRoot\settings.local.ps1") { . "$PSScriptRoot\settings.local.ps1" }   # 이 PC 에서만 다른 값. 업그레이드 때 유지, Git 제외
# 화면 언어: 설치할 때 정한 서버의 기본 언어(teamcode.sh lang). 한국어, 영어, 일본어 순서로 적고 1개만 표시
[Console]::OutputEncoding = [Text.Encoding]::UTF8
function Get-Lang { "$(wsl.exe -d $Distro -- bash -lc "sed -n s/^TEAMCODE_LANG=//p $TeamCodeDir/.env 2>/dev/null")".Trim() }
$Lang = Get-Lang
function T($ko, $en, $ja) { if ($Lang -eq "en") { $en } elseif ($Lang -eq "ja") { $ja } else { $ko } }
