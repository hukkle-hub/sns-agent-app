# 민앤팜 PC 도우미 v3
#  하는 일: 팀에이전트의 완성본을 날짜별 폴더에 저장하고, 앱에서 옛 영상을 누르면 그 파일만 잠깐 올려 준다.
#            지원사업 공고(기업마당)처럼 한국에서만 열리는 공개 게시판을 대신 읽어 앱에 보내 준다.
#            앱에서 승인한 동심파괴 대본을 이 PC에서 영상으로 만들어 앱에 올려 준다(유튜브에는 올리지 않는다).
#  안 하는 일: 로그인이 필요한 곳은 열지 않는다. 보관 폴더 밖의 파일을 읽거나 보내지 않는다. 아무것도 지우지 않는다.
param([switch]$Install, [switch]$Run, [switch]$Uninstall, [switch]$Once, [string]$Folder, [string]$Server = "https://sns-agent-backend.onrender.com")
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$OkHost = "iuwqwjxgghzmlvhkxusy.supabase.co"
if ($env:MF_TEST_HOST) { $OkHost = $env:MF_TEST_HOST }
$Base = $env:LOCALAPPDATA; if (-not $Base) { $Base = $env:HOME }
$AppDir = Join-Path $Base "MinanfarmHelper"
$CfgPath = Join-Path $AppDir "config.json"
$Utf8Bom = New-Object System.Text.UTF8Encoding($true)
$IsWin = ($env:OS -eq "Windows_NT")
$RenderDir = Join-Path $AppDir "render"; $EnvDir = Join-Path $AppDir "render-env"; $JobDir = Join-Path $AppDir "job"
$RenderPy = Join-Path $EnvDir "Scripts\python.exe"; if (-not $IsWin) { $RenderPy = Join-Path $EnvDir "bin/python" }
$script:Health = $null; $script:HealthAt = [DateTime]::MinValue; $script:PrepAt = [DateTime]::MinValue

function Post($cfg, $path, $obj) {
  $h = @{}
  if ($cfg.token) { $h["Authorization"] = "Bearer " + $cfg.token }
  $b = [Text.Encoding]::UTF8.GetBytes(($obj | ConvertTo-Json -Depth 6 -Compress))
  Invoke-RestMethod -Uri ($cfg.server + $path) -Method Post -Headers $h -ContentType "application/json; charset=utf-8" -Body $b -TimeoutSec 120
}
function Test-Host($url) { try { $u = [Uri]$url; return ($u.Host -eq $OkHost) } catch { return $false } }
# 공개 게시판만 읽는다: 아래 주소가 아니면 열지 않는다. 로그인 정보는 쓰지 않는다
function Read-Page($cfg, $j) {
  if ([string]$j.url -notmatch '^https://www\.bizinfo\.go\.kr/(robots\.txt$|sii/siia/selectSIIA200View\.do\?)' -and -not ($env:MF_TEST_HOST -and [string]$j.url -match '^http://127\.0\.0\.1')) { return }
  $st = 0; $txt = ""
  try { $q = Invoke-WebRequest -Uri $j.url -UseBasicParsing -TimeoutSec 40 -MaximumRedirection 0 -UserAgent "MinanfarmPaper/1.0 (personal RSS reader)"; $st = [int]$q.StatusCode; $txt = [Text.Encoding]::UTF8.GetString($q.RawContentStream.ToArray()) }
  catch { try { $st = [int]$_.Exception.Response.StatusCode } catch { $st = 0 } }
  return (Post $cfg "/api/pc/read" @{ id = $j.id; status = $st; text = $txt }).ok
}
function Clean($s) { $t = ([string]$s) -replace '[\\/:*?"<>|\x00-\x1f]', '-'; $t = ($t -replace '\s+', ' ').Trim(' ', '.'); if ($t.Length -gt 60) { $t = $t.Substring(0, 60) }; if (-not $t) { $t = "이름없음" }; return $t }
function Read-Cfg {
  $c = Get-Content -LiteralPath $CfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
  $sec = ConvertTo-SecureString $c.secret
  $p = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
  try { $tok = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($p) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($p) }
  return @{ server = $c.server; folder = $c.folder; token = $tok }
}
function Read-Index($root) {
  $f = Join-Path $root "보관목록.json"; $m = @{}
  if (Test-Path -LiteralPath $f) { $o = Get-Content -LiteralPath $f -Raw -Encoding UTF8 | ConvertFrom-Json; foreach ($p in $o.PSObject.Properties) { $m[$p.Name] = [string]$p.Value } }
  return $m
}
function Write-Index($root, $m) {
  $f = Join-Path $root "보관목록.json"; $t = $f + ".new"
  [IO.File]::WriteAllText($t, ($m | ConvertTo-Json -Depth 3), $Utf8Bom); Move-Item -LiteralPath $t -Destination $f -Force
}
function Note($root, $msg) { try { [IO.File]::WriteAllText((Join-Path $root "도우미 상태.txt"), ((Get-Date -Format "yyyy-MM-dd HH:mm") + "  " + $msg + "`r`n"), $Utf8Bom) } catch { } }

# ---- 영상 제작. 만드는 일은 따로 도는 프로그램(render\job.py)이 하고, 여기서는 맡기고 살피고 올리기만 한다
function Read-Json($f) { if (-not (Test-Path -LiteralPath $f)) { return $null }; try { return (Get-Content -LiteralPath $f -Raw -Encoding UTF8 | ConvertFrom-Json) } catch { return $null } }
function Start-Py($argv, $log) {
  $q = @(); foreach ($a in $argv) { $q += ('"' + $a + '"') }
  $o = @{ FilePath = $RenderPy; ArgumentList = $q; WorkingDirectory = $RenderDir; PassThru = $true; RedirectStandardOutput = $log; RedirectStandardError = ($log + ".err") }
  if ($IsWin) { $o["WindowStyle"] = "Hidden" }
  return (Start-Process @o)
}
function Can-Make { return ((Test-Path -LiteralPath $RenderPy) -and (Test-Path -LiteralPath (Join-Path $RenderDir "job.py"))) }
function Get-Health {
  if (-not (Can-Make)) { return $null }
  $wait = 30; if ($script:Health -and -not ($script:Health.tts -and $script:Health.image -and $script:Health.render)) { $wait = 5 }
  if ($script:Health -and ((Get-Date) - $script:HealthAt).TotalMinutes -lt $wait) { return $script:Health }
  $f = Join-Path $AppDir "health.json"
  try {
    if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force }
    $p = Start-Py @("job.py", "health", $f) (Join-Path $AppDir "health.log"); if (-not $p.WaitForExit(60000)) { $p.Kill() }
    $script:Health = Read-Json $f
  } catch { $script:Health = $null }
  if (-not $script:Health) { $script:Health = New-Object PSObject -Property @{ python = $false; render = $false; tts = $false; image = $false } }
  $script:HealthAt = Get-Date
  # 설치할 때 목소리 파일을 못 받았으면 한 시간에 한 번씩 다시 받아 본다
  if (-not $script:Health.tts -and ((Get-Date) - $script:PrepAt).TotalMinutes -gt 60) { $script:PrepAt = Get-Date; try { Start-Py @("job.py", "prepare") (Join-Path $AppDir "prepare.log") | Out-Null } catch { } }
  return $script:Health
}
function Clear-Job { if (Test-Path -LiteralPath $JobDir) { Remove-Item -LiteralPath $JobDir -Recurse -Force -ErrorAction SilentlyContinue } }
function Get-JobProc { $f = Join-Path $JobDir "pid.txt"; if (-not (Test-Path -LiteralPath $f)) { return $null }; try { $p = Get-Process -Id ([int](Get-Content -LiteralPath $f -Raw)) -ErrorAction Stop; if ($p.ProcessName -match "python" -and -not $p.HasExited) { return $p } } catch { }; return $null }
function New-Job($j) {
  if ([string]$j.id -notmatch '^dark_[0-9]{8}_[a-z0-9]+$' -or [string]$j.day -notmatch '^\d{4}-\d{2}-\d{2}$') { return }
  Clear-Job; New-Item -ItemType Directory -Path $JobDir -Force | Out-Null
  [IO.File]::WriteAllText((Join-Path $JobDir "job.json"), ($j | ConvertTo-Json -Depth 6), $Utf8Bom)
  $p = Start-Py @("-u", "job.py", "make", $JobDir) (Join-Path $JobDir "log.txt")
  [IO.File]::WriteAllText((Join-Path $JobDir "pid.txt"), [string]$p.Id)
}
# 맡은 일이 있으면 살피고, 아직 하는 중이면 그 id 를 돌려준다
function Step-Job($cfg) {
  $j = Read-Json (Join-Path $JobDir "job.json"); if (-not $j) { return "" }
  $s = Read-Json (Join-Path $JobDir "status.json"); $b = @{ id = $j.id; v = $j.v }
  if ($s -and $s.st -eq "done") {
    $mp4 = Join-Path $JobDir "final.mp4"; $jpg = Join-Path $JobDir "poster.jpg"
    # 먼저 이 PC에 보관하고, 그다음 앱에 올린다. 올리다 끊겨도 영상은 남는다
    $dir = Join-Path (Join-Path $cfg.folder $j.day.Substring(0, 7)) $j.day; New-Item -ItemType Directory -Path $dir -Force | Out-Null
    $name = "동심파괴_" + (Clean $j.key) + "_영상"; if ([int]$j.v -gt 1) { $name += "_대본" + [int]$j.v }
    $file = Join-Path $dir ($name + ".mp4"); Copy-Item -LiteralPath $mp4 -Destination $file -Force
    $idx = Read-Index $cfg.folder; $idx["S:" + $j.id] = $file.Substring($cfg.folder.Length).TrimStart('\', '/'); Write-Index $cfg.folder $idx
    $r = Post $cfg "/api/pc/make" ($b + @{ st = "ready" })
    if ($r.stop) { Clear-Job; return "" }
    if (-not (Test-Host $r.put) -or -not (Test-Host $r.putPoster)) { throw "올릴 주소가 이상해요" }
    Invoke-RestMethod -Uri $r.putPoster -Method Put -Headers @{ "x-upsert" = "true" } -ContentType "image/jpeg" -InFile $jpg -TimeoutSec 120 | Out-Null
    Invoke-RestMethod -Uri $r.put -Method Put -Headers @{ "x-upsert" = "true" } -ContentType "video/mp4" -InFile $mp4 -TimeoutSec 600 | Out-Null
    $d = Post $cfg "/api/pc/make" ($b + @{ st = "done"; sec = $s.sec; size = $s.size; sync = $s.sync })
    if ($d.ok -or $d.stop) { Clear-Job; return "" }
    return [string]$j.id
  }
  $p = Get-JobProc
  if ($p -and -not ($s -and $s.st -eq "error")) {
    $step = "준비"; if ($s) { $step = [string]$s.step }
    $r = Post $cfg "/api/pc/make" ($b + @{ st = "making"; step = $step })
    if ($r.stop) { try { $p.Kill() } catch { }; Clear-Job; return "" }
    return [string]$j.id
  }
  $err = "제작 프로그램이 도중에 멈췄어요."; if ($s -and $s.err) { $err = [string]$s.err } else { $l = Join-Path $JobDir "log.txt.err"; if (Test-Path -LiteralPath $l) { $t = @(Get-Content -LiteralPath $l -Encoding UTF8 | Where-Object { $_.Trim() }); if ($t.Count) { $err += " " + $t[-1] } } }
  Post $cfg "/api/pc/make" ($b + @{ st = "error"; err = $err }) | Out-Null
  foreach ($n in @("log.txt", "log.txt.err")) { $l = Join-Path $JobDir $n; if (Test-Path -LiteralPath $l) { Copy-Item -LiteralPath $l -Destination (Join-Path $AppDir ("last-" + $n)) -Force } }
  Clear-Job; $script:HealthAt = [DateTime]::MinValue; return ""
}

function Sync-Once($cfg) {
  $root = $cfg.folder
  if (-not (Test-Path -LiteralPath $root)) { New-Item -ItemType Directory -Path $root -Force | Out-Null }
  $busy = ""; try { $busy = Step-Job $cfg } catch { if ([string]$_.Exception.Message -match "401") { throw }; $busy = "?" }   # 영상 올리기가 끊겨도 다른 일은 계속하고 다음에 다시 올린다
  $q = @{ name = [Environment]::MachineName; folder = $root; can = "read" }
  if (Can-Make) { $q.can = "read,make"; $q["health"] = Get-Health; $q["busy"] = $busy }
  $r = Post $cfg "/api/pc/list" $q
  if (-not $busy) { foreach ($m in @($r.make)) { if ($m) { New-Job $m; break } } }
  $idx = Read-Index $root; $n = 0
  foreach ($i in @($r.items)) {
    if (-not $i) { continue }
    if ($i.id -notmatch '^[a-z]+_[0-9]{8}_[a-z0-9]+$' -or $i.day -notmatch '^\d{4}-\d{2}-\d{2}$') { continue }
    $dir = Join-Path (Join-Path $root $i.day.Substring(0, 7)) $i.day
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    $name = (Clean $i.kind) + "_" + (Clean $i.name); $v = [int]$i.v; if ($v -gt 1) { $name += "_고침" + ($v - 1) }
    if ($i.url) {
      if (-not (Test-Host $i.url)) { continue }
      $file = Join-Path $dir ($name + ".mp4"); $part = $file + ".part"
      Invoke-WebRequest -Uri $i.url -OutFile $part -UseBasicParsing -TimeoutSec 300
      if ((Get-Item -LiteralPath $part).Length -lt 10000) { continue }
      Move-Item -LiteralPath $part -Destination $file -Force
      $idx[$i.id] = $file.Substring($root.Length).TrimStart('\', '/')
      Write-Index $root $idx
      [IO.File]::WriteAllText((Join-Path $dir ($name + "_설명글.txt")), (([string]$i.text) -replace "`r?`n", "`r`n"), $Utf8Bom)
    } else {
      [IO.File]::WriteAllText((Join-Path $dir ($name + ".txt")), (([string]$i.text) -replace "`r?`n", "`r`n"), $Utf8Bom)
    }
    Post $cfg "/api/pc/saved" @{ id = $i.id; v = $v } | Out-Null; $n++
  }
  foreach ($w in @($r.want)) {
    if (-not $w) { continue }
    $rel = $idx[[string]$w.id]; $full = ""
    if ($rel) { $full = [IO.Path]::GetFullPath((Join-Path $root $rel)) }
    $inside = $full -and $full.StartsWith([IO.Path]::GetFullPath($root).TrimEnd('\', '/') + [IO.Path]::DirectorySeparatorChar) -and $full.EndsWith(".mp4") -and (Test-Path -LiteralPath $full)
    if (-not $inside) { Post $cfg "/api/pc/back" @{ id = $w.id; missing = $true } | Out-Null; continue }
    if (-not (Test-Host $w.put)) { continue }
    Invoke-RestMethod -Uri $w.put -Method Put -Headers @{ "x-upsert" = "true" } -ContentType "video/mp4" -InFile $full -TimeoutSec 300 | Out-Null
    Post $cfg "/api/pc/back" @{ id = $w.id } | Out-Null; $n++
  }
  foreach ($j in @($r.read)) { if (-not $j) { continue }; if (-not (Read-Page $cfg $j)) { break }; Start-Sleep -Milliseconds 1500 }
  return $n
}

function Find-Python {   # 3.10 ~ 3.13. 윈도우 스토어로 가는 빈 껍데기는 거른다
  $c = @(); foreach ($v in @("3.12", "3.11", "3.13", "3.10")) { $c += ,@("py", ("-" + $v)); $c += ,@((Join-Path $Base ("Programs\Python\Python" + $v.Replace(".", "") + "\python.exe"))) }
  $c += ,@("python"); $c += ,@("python3")
  foreach ($x in $c) { try { $rest = @(); if ($x.Count -gt 1) { $rest = @($x[1]) }; $o = & $x[0] @rest "-c" "import sys;print(sys.executable if (3,10)<=sys.version_info[:2]<=(3,13) else '')" 2>$null; if ($LASTEXITCODE -eq 0 -and $o) { return [string]@($o)[-1] } } catch { } }
  return $null
}
function Install-Render {
  $src = Join-Path (Split-Path -Parent $PSCommandPath) "render"; if (-not (Test-Path -LiteralPath $src)) { return }
  Write-Host ""; Write-Host "  앱에서 승인한 동심파괴 대본을 이 PC에서 영상으로 만들까요?"
  $a = $env:MF_TEST_MAKE; if (-not $a) { $a = Read-Host "  만들려면 Enter, 이 PC에서는 안 만들려면 0" }
  if ($a -eq "0") { return }
  $py = Find-Python
  if (-not $py -and (Get-Command winget -ErrorAction SilentlyContinue)) {
    $a = Read-Host "  파이썬이 필요해요. 지금 공식 파이썬 3.12를 설치하려면 Enter, 나중에 하려면 0"
    if ($a -ne "0") { & winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements | Out-Host; $py = Find-Python }
  }
  if (-not $py) { Write-Host "  파이썬 3.12가 있어야 해요. python.org 에서 받아 설치한 뒤 install.cmd 를 다시 눌러 주세요."; Write-Host "  나머지 기능은 그대로 설치합니다."; return }
  # 윈도우에서는 명령이 경고만 내도 멈출 수 있어 이 동안만 느슨하게 둔다. 성공했는지는 끝에서 따로 확인한다
  $keep = $ErrorActionPreference; $ErrorActionPreference = "Continue"
  try {
    Write-Host "  제작 프로그램을 준비하는 중이에요. 처음엔 5분쯤 걸려요."
    if (Test-Path -LiteralPath $RenderDir) { Remove-Item -LiteralPath $RenderDir -Recurse -Force }
    New-Item -ItemType Directory -Path $AppDir -Force | Out-Null; Copy-Item -LiteralPath $src -Destination $RenderDir -Recurse -Force
    if (-not (Test-Path -LiteralPath $RenderPy)) { & $py -m venv $EnvDir 2>&1 | Out-Null }
    $log = Join-Path $AppDir "install-log.txt"
    & $RenderPy -m pip install --disable-pip-version-check -q -r (Join-Path $RenderDir "requirements.txt") *> $log
    Write-Host "  목소리 파일을 받는 중이에요."
    Push-Location $RenderDir; & $RenderPy job.py prepare *>> $log; Pop-Location
    $script:Health = $null; $h = Get-Health
    Write-Host ""; Write-Host "  제작 준비"
    foreach ($k in @(@("render", "영상 조립"), @("tts", "음성 (Supertonic)"), @("image", "그림 (ComfyUI)"))) { $m = "없음"; if ($h.($k[0])) { $m = "됨" }; Write-Host ("   - " + $k[1] + ": " + $m) }
    if ($h.why) { Write-Host ("   " + $h.why); Write-Host "   자세한 기록: $log"; Write-Host "   준비되면 도우미가 알아서 알아차려요. 다시 설치하지 않아도 됩니다." }
  } finally { $ErrorActionPreference = $keep }
}
if ($Install) {
  Write-Host ""; Write-Host "  민앤팜 PC 도우미를 설치합니다." ; Write-Host ""
  $folder = $Folder; $old = $null
  if (Test-Path -LiteralPath $CfgPath) {   # 이미 쓰던 PC면 폴더와 비밀번호를 다시 묻지 않는다
    try { $old = Read-Cfg; $a = Invoke-RestMethod -Uri ($old.server + "/api/auth-check") -Headers @{ Authorization = "Bearer " + $old.token } -TimeoutSec 120; if (-not $a.ok) { $old = $null } } catch { $old = $null }
    if ($old) { if (-not $folder) { $folder = $old.folder }; Write-Host "  쓰시던 설정 그대로 새 버전으로 바꿉니다."; Write-Host "  $folder" }
  }
  if (-not $folder) {
    $docs = [Environment]::GetFolderPath("MyDocuments"); $folder = Join-Path $docs "민앤팜 보관함"
    Write-Host "  저장할 폴더: $folder"; $a = Read-Host "  그대로 쓰려면 Enter, 다른 곳을 고르려면 1"
    if ($a -eq "1") { Add-Type -AssemblyName System.Windows.Forms; $d = New-Object System.Windows.Forms.FolderBrowserDialog; $d.Description = "완성본을 저장할 곳을 고르세요"; if ($d.ShowDialog() -eq "OK") { $folder = Join-Path $d.SelectedPath "민앤팜 보관함" } }
  }
  $cfg = @{ server = $Server.TrimEnd('/'); token = "" }; $tok = $null
  if ($old) { $tok = $old.token; $cfg.server = $old.server }
  for ($k = 0; $k -lt 3 -and -not $tok; $k++) {
    $pw = $env:MF_TEST_PW
    if (-not $pw) { $s = Read-Host "  팀에이전트 앱 비밀번호 (글자는 안 보여요)" -AsSecureString; $p = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s); try { $pw = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($p) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($p) } }
    Write-Host "  확인하는 중이에요. 처음엔 1분쯤 걸릴 수 있어요."
    try { $x = Post $cfg "/api/login" @{ password = $pw }; $tok = $x.token } catch { }
    $pw = $null; if (-not $tok) { Write-Host "  비밀번호가 맞지 않거나 서버에 닿지 못했어요. 다시 해 주세요." }
  }
  if (-not $tok) { Write-Host "  설치하지 못했어요."; exit 1 }
  New-Item -ItemType Directory -Path $AppDir -Force | Out-Null; New-Item -ItemType Directory -Path $folder -Force | Out-Null
  $me = Join-Path $AppDir "helper.ps1"; if ($PSCommandPath -ne $me) { Copy-Item -LiteralPath $PSCommandPath -Destination $me -Force }
  Install-Render
  $secret = ConvertTo-SecureString $tok -AsPlainText -Force | ConvertFrom-SecureString
  [IO.File]::WriteAllText($CfgPath, (@{ server = $cfg.server; folder = $folder; secret = $secret } | ConvertTo-Json), $Utf8Bom)
  if ($env:APPDATA) {
    # 돌고 있던 옛 도우미를 멈춘다. 안 그러면 새 것이 켜지지 않는다
    try { Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -match 'MinanfarmHelper' -and $_.CommandLine -match '-Run' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; Start-Sleep -Seconds 1 } catch { }
    $lnk = Join-Path ([Environment]::GetFolderPath("Startup")) "민앤팜 PC 도우미.lnk"
    $w = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk); $w.TargetPath = "powershell.exe"; $w.Arguments = '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $me + '" -Run'; $w.WindowStyle = 7; $w.Save()
    Start-Process powershell.exe -WindowStyle Hidden -ArgumentList @("-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-File", ('"' + $me + '"'), "-Run")
  }
  Write-Host ""; Write-Host "  다 됐어요. 완성본이 이 폴더에 날짜별로 쌓입니다."; Write-Host "  $folder"; Write-Host "  PC를 켜면 저절로 시작돼요. 이 창은 닫아도 됩니다."; exit 0
}
if ($Uninstall) {
  try { Remove-Item -LiteralPath (Join-Path ([Environment]::GetFolderPath("Startup")) "민앤팜 PC 도우미.lnk") -Force } catch { }
  [IO.File]::WriteAllText((Join-Path $AppDir "stop"), "1"); try { Remove-Item -LiteralPath $CfgPath -Force } catch { }
  Write-Host "  도우미를 껐어요. 저장된 파일은 그대로 있어요. (1분 안에 멈춰요)"; exit 0
}
# ---- 계속 돌기
if ($Once) { $cfg = Read-Cfg; $n = Sync-Once $cfg; Write-Host "저장·전송 $n"; exit 0 }
$stop = Join-Path $AppDir "stop"; if (Test-Path -LiteralPath $stop) { Remove-Item -LiteralPath $stop -Force }
$first = $false; $mx = New-Object Threading.Mutex($true, "MinanfarmHelper", [ref]$first); if (-not $first) { exit 0 }
$cfg = Read-Cfg; $sleep = 60
while (-not (Test-Path -LiteralPath $stop)) {
  try { $n = Sync-Once $cfg; Note $cfg.folder "연결됨"; $sleep = 60 }
  catch {
    $m = [string]$_.Exception.Message
    if ($m -match "401") { Note $cfg.folder "비밀번호가 바뀐 것 같아요. 설치 파일을 다시 실행해 주세요."; $sleep = 600 } else { Note $cfg.folder ("잠시 연결이 안 돼요: " + $m); $sleep = [Math]::Min(900, $sleep * 2) }
  }
  Start-Sleep -Seconds $sleep
}
