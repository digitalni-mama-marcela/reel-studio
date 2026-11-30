# Reel Studio (Digitalni Mama Marcela): launcher for Windows 10 and 11.
#
# Usage:  powershell -NoProfile -ExecutionPolicy Bypass -File spust.ps1 <step> [options]   (the same steps as start.py)
#
# The computer needs nothing but what Windows ships (PowerShell 5.1, .NET). No Python, no winget, no admin rights,
# nothing installed system-wide. Everything lands in the studio data folder:
#   %USERPROFILE%\.claude-reel-studio               (REEL_STUDIO_DATA overrides it, for tests)
#   Not in AppData: the Claude app on Windows is a packaged (MSIX) app and Windows silently redirects
#   its writes to AppData into AppData\Local\Packages\Claude_...\LocalCache. Links uv makes there point to
#   the place that does not exist (found on a real Windows laptop, 12 Nov 2026). The home folder is not
#   redirected; Claude Code keeps its own .claude folder there too.
# What it does:
#   1. gets the studio its own copy of uv (pinned version, checked against its SHA-256) into <data>\uv
#   2. uv gets the studio its own Python 3.12 into <data>\python. Always the x64 build: the speech engine has no
#      Windows ARM build, and Windows 11 on ARM runs x64 programs. Only uv-managed Pythons are used, so the
#      Microsoft Store "python3" placeholder is never touched.
#   3. runs start.py with that Python
# Output: STATUS lines in English for Claude; start.py then prints its own Czech lines for the customer.
#
# Smart App Control (Windows 11, "Inteligentni rizeni aplikaci" in Czech): it lets only signed programs and programs
# Microsoft's cloud already knows run. The studio's own uv and its downloaded Python are neither, so on a PC where it
# is ON this launcher does not use uv at all. It installs the SIGNED Python 3.12 from python.org for this Windows user
# only (no admin rights, into <data>\python-podepsany, signature checked before it runs) and start.py builds the
# studio from it with older, widely used libraries. The same route is the safety net when the studio's own uv or
# Python will not start for any other reason (another security program). Nothing here ever turns Smart App Control
# off, and nobody should: it protects the PC. Written to work in PowerShell's Constrained Language Mode too (only
# cmdlets, no .NET method calls in that route), which unsigned scripts may get under Smart App Control. NOT TESTED
# on a Windows PC with Smart App Control on (none available); zkouska-instalace.yml runs the same route with
# REEL_STUDIO_SAC=on on a plain Windows runner.
#
# Keep this file ASCII only: Windows PowerShell 5.1 reads a file without a byte order mark as ANSI, not UTF-8.

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'      # downloads are many times slower with the progress bar on

$UvVersion = '0.12.24'
$UvSha256  = '7c38608c8a18ee137d748a1773053b07ec8f3a30fab49aebaa6f4e4efeceb019'
$UvUrl     = "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-x86_64-pc-windows-msvc.zip"
$PyRequest = 'cpython-3.12-windows-x86_64-none'

$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$StudioArgs = $args          # functions get their own $args, so keep the script's here

$Data = $env:REEL_STUDIO_DATA
if (-not $Data) {
    $Home0 = $env:USERPROFILE
    if (-not $Home0) { $Home0 = $HOME }
    $Data = Join-Path $Home0 '.claude-reel-studio'
}
$UvDir = Join-Path $Data 'uv'
$Uv = Join-Path $UvDir 'uv.exe'

function Stop-Missing([string]$What, [string]$Why) {
    Write-Output "STATUS $What MISSING ($Why)"
    Write-Output 'NOT READY'
    exit 1
}

function Test-Uv {
    if (-not (Test-Path -LiteralPath $Uv -PathType Leaf)) { return $false }
    try {
        & $Uv --version *> $null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}

function Get-Sha256([string]$Path) {
    # .NET, not Get-FileHash: started from PowerShell 7, Windows PowerShell 5.1 can fail to load the module
    # Get-FileHash lives in. .NET is always there.
    try {
        $stream = [IO.File]::OpenRead($Path)
        try {
            $sha = [Security.Cryptography.SHA256]::Create()
            return ([BitConverter]::ToString($sha.ComputeHash($stream))).Replace('-', '').ToLower()
        } finally { $stream.Dispose() }
    } catch { return '' }
}

# ---- Smart App Control and the signed Python -------------------------------------------------------------
$SignedPyVersion = '3.12.10'    # the last 3.12 with a Windows installer on python.org
$SignedPyUrl = "https://www.python.org/ftp/python/$SignedPyVersion/python-$SignedPyVersion-amd64.exe"
$SignedPyDir = Join-Path $Data 'python-podepsany'
$SignedMarker = Join-Path $Data 'jede-podepsany'
$script:SignedPy = $null

function Get-SacState {
    # 'on' (blocks), 'eval' (only watches), 'off' or 'unknown'. REEL_STUDIO_SAC=on|eval|off overrides it (tests).
    if ($env:REEL_STUDIO_SAC) { return $env:REEL_STUDIO_SAC.ToLower() }
    try {
        $p = Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy' -Name 'VerifiedAndReputablePolicyState' -ErrorAction Stop
        $v = [int]$p.VerifiedAndReputablePolicyState
        if ($v -eq 1) { return 'on' }
        if ($v -eq 2) { return 'eval' }
        if ($v -eq 0) { return 'off' }
        return 'unknown'
    } catch { return 'unknown' }
}

function Test-PsfSigned([string]$Path) {
    # True only for a valid Authenticode signature of the Python Software Foundation.
    try {
        $sig = Get-AuthenticodeSignature -LiteralPath $Path -ErrorAction Stop
        if ($sig.Status -ne 'Valid') { return $false }
        if (-not $sig.SignerCertificate) { return $false }
        return [bool]($sig.SignerCertificate.Subject -match 'Python Software Foundation')
    } catch { return $false }
}

function Test-PyRuns([string]$Py) {
    try {
        & $Py -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32 else 1)' *> $null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}

function Save-Download([string]$Url, [string]$To) {
    # A cmdlet first (it also works in Constrained Language Mode), the .NET WebClient second.
    try {
        Invoke-WebRequest -Uri $Url -OutFile $To -UseBasicParsing -ErrorAction Stop
        if (Test-Path -LiteralPath $To -PathType Leaf) { return $true }
    } catch { }
    try {
        (New-Object Net.WebClient).DownloadFile($Url, $To)
        if (Test-Path -LiteralPath $To -PathType Leaf) { return $true }
    } catch { }
    return $false
}

function Find-SignedPython {
    # A python.org Python 3.12 that is signed and starts. Never the Microsoft Store placeholder, never uv's.
    $cands = @((Join-Path $SignedPyDir 'python.exe'))
    # REEL_STUDIO_PODEPSANY_JEN_VLASTNI=1 (tests): look only in the studio's own folder, so the silent installer is exercised
    if (-not $env:REEL_STUDIO_PODEPSANY_JEN_VLASTNI) {
        foreach ($key in @('HKCU:\Software\Python\PythonCore\3.12\InstallPath', 'HKLM:\Software\Python\PythonCore\3.12\InstallPath')) {
            try {
                $exe = (Get-ItemProperty -LiteralPath $key -ErrorAction Stop).ExecutablePath
                if ($exe) { $cands += $exe }
            } catch { }
        }
        if ($env:LOCALAPPDATA) { $cands += (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe') }
        if ($env:ProgramFiles) { $cands += (Join-Path $env:ProgramFiles 'Python312\python.exe') }
    }
    foreach ($c in $cands) {
        if (-not $c) { continue }
        if ($c -match 'WindowsApps') { continue }
        if (-not (Test-Path -LiteralPath $c -PathType Leaf)) { continue }
        if (-not (Test-PsfSigned $c)) { continue }
        if (Test-PyRuns $c) { return $c }
    }
    return $null
}

function Install-SignedPython {
    # Downloads the python.org installer, runs it only when its signature is the Python Software Foundation's,
    # installs for this Windows user into the studio folder (no admin, no PATH change, no launcher, no shortcuts).
    # Sets $script:SignedPy; ends the script with a clear line when it cannot.
    Write-Output 'STATUS python: getting the signed Python 3.12 from python.org (about 27 MB, one time, only for this Windows user, no admin rights)'
    try { New-Item -ItemType Directory -Force -Path $Data | Out-Null } catch { Stop-Missing 'python' "could not create $Data" }
    $installer = Join-Path $Data "python-$SignedPyVersion-amd64.exe"
    if (Test-Path -LiteralPath $installer) { Remove-Item -LiteralPath $installer -Force -ErrorAction SilentlyContinue }
    $ok = $false
    for ($try = 1; $try -le 3 -and -not $ok; $try++) {
        if ($try -gt 1) {
            Write-Output "STATUS python: the download did not finish, trying again (attempt $try of 3)"
            Start-Sleep -Seconds 3
        }
        $ok = (Save-Download $SignedPyUrl $installer)
        if ($ok) { $ok = ((Get-Item -LiteralPath $installer).Length -gt 20000000) }
        if ((-not $ok) -and (Test-Path -LiteralPath $installer)) { Remove-Item -LiteralPath $installer -Force -ErrorAction SilentlyContinue }
    }
    if (-not $ok) { Stop-Missing 'python' 'no internet, or python.org could not be reached' }
    if (-not (Test-PsfSigned $installer)) {
        Remove-Item -LiteralPath $installer -Force -ErrorAction SilentlyContinue
        Stop-Missing 'python' 'the Python installer is not signed by the Python Software Foundation (or the signature could not be checked), so it was not run'
    }
    $log = Join-Path $Data 'python-instalace.log'
    $installArgs = '/quiet InstallAllUsers=0 PrependPath=0 Include_launcher=0 Include_test=0 Include_doc=0 Shortcuts=0 Include_pip=1 TargetDir="' + $SignedPyDir + '" /log "' + $log + '"'
    $proc = Start-Process -FilePath $installer -ArgumentList $installArgs -Wait -PassThru
    Remove-Item -LiteralPath $installer -Force -ErrorAction SilentlyContinue
    if (($proc.ExitCode -ne 0) -and ($proc.ExitCode -ne 3010)) {
        Stop-Missing 'python' "the signed Python installer ended with code $($proc.ExitCode); log: ${log}. Send this output to Marcela. Do NOT turn Smart App Control off"
    }
    $py = Join-Path $SignedPyDir 'python.exe'
    $exists = Test-Path -LiteralPath $py -PathType Leaf
    $sigOk = $false
    $runs = $false
    if ($exists) { $sigOk = Test-PsfSigned $py }
    if ($sigOk) { $runs = Test-PyRuns $py }
    if (-not $runs) {
        Stop-Missing 'python' "the signed Python was installed but cannot be used (python.exe present: $exists, PSF signature valid: $sigOk, starts: $runs, installer code: $($proc.ExitCode)); log: ${log}. Send this output to Marcela. Do NOT turn Smart App Control off"
    }
    $script:SignedPy = $py
}

function Start-WithSignedPython([string]$Why) {
    Write-Output "STATUS python: using the signed Python from python.org ($Why)"
    $py = Find-SignedPython
    if (-not $py) {
        Install-SignedPython
        $py = $script:SignedPy
    }
    try { New-Item -ItemType Directory -Force -Path $Data | Out-Null; Set-Content -LiteralPath $SignedMarker -Value $Why -ErrorAction Stop } catch { }
    $env:REEL_STUDIO_PODEPSANY_PYTHON = $py
    $env:REEL_STUDIO_DATA = $Data
    $env:PYTHONIOENCODING = 'utf-8'
    $env:PYTHONUTF8 = '1'
    $env:UV_PYTHON_DOWNLOADS = 'never'
    $env:UV_PYTHON_PREFERENCE = 'only-system'
    Write-Output 'STATUS python OK (3.12, signed by the Python Software Foundation)'
    & $py (Join-Path $Here 'start.py') @StudioArgs
    exit $LASTEXITCODE
}

$Sac = Get-SacState
if ($Sac -eq 'on') {
    Write-Output 'STATUS sac: Smart App Control is ON on this PC. It stays ON. For Claude: do NOT turn it off, do NOT open Windows Security, do NOT use computer use for it, do NOT tell the customer to change any security setting. The studio works with it on.'
    Start-WithSignedPython 'Smart App Control is on'
}
if (Test-Path -LiteralPath $SignedMarker) {
    Start-WithSignedPython 'this PC needed it before'
}

if (-not (Test-Uv)) {
    Write-Output 'STATUS uv: getting the studio its own copy of uv (about 16 MB, one time)'
    try { New-Item -ItemType Directory -Force -Path $Data | Out-Null } catch { Stop-Missing 'uv' "could not create $Data" }
    $zip = Join-Path $Data 'uv-download.zip'
    $unpack = Join-Path $Data 'uv.unpack'
    foreach ($left in @($zip, $unpack)) {       # leftovers of a run that was cut off
        if (Test-Path -LiteralPath $left) { Remove-Item -LiteralPath $left -Recurse -Force -ErrorAction SilentlyContinue }
    }
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }
    $ok = $false
    for ($try = 1; $try -le 3 -and -not $ok; $try++) {
        if ($try -gt 1) {
            Write-Output "STATUS uv: the download did not finish, trying again (attempt $try of 3)"
            Start-Sleep -Seconds 3
        }
        try {
            try { (New-Object Net.WebClient).DownloadFile($UvUrl, $zip) }
            catch { Invoke-WebRequest -Uri $UvUrl -OutFile $zip -UseBasicParsing }
            $ok = (Test-Path -LiteralPath $zip -PathType Leaf)
        } catch {
            if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue }
        }
    }
    if (-not $ok) { Stop-Missing 'uv' 'no internet, or GitHub could not be reached' }
    if ((Get-Sha256 $zip) -ne $UvSha256) {
        Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
        Stop-Missing 'uv' 'the download did not pass its checksum, so it was not used'
    }
    New-Item -ItemType Directory -Force -Path $unpack | Out-Null
    $tar = Get-Command tar -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($tar) { & $tar.Source -xf $zip -C $unpack 2> $null }
    $exe = Get-ChildItem -LiteralPath $unpack -Recurse -Filter 'uv.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $exe) {
        try { Expand-Archive -LiteralPath $zip -DestinationPath $unpack -Force } catch { }
        $exe = Get-ChildItem -LiteralPath $unpack -Recurse -Filter 'uv.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
    }
    Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
    if (-not $exe) {
        Remove-Item -LiteralPath $unpack -Recurse -Force -ErrorAction SilentlyContinue
        Stop-Missing 'uv' 'the download could not be unpacked'
    }
    New-Item -ItemType Directory -Force -Path $UvDir | Out-Null
    Move-Item -LiteralPath $exe.FullName -Destination $Uv -Force
    Remove-Item -LiteralPath $unpack -Recurse -Force -ErrorAction SilentlyContinue
    if (-not (Test-Uv)) {
        Write-Output 'STATUS uv: the downloaded uv does not run here (antivirus or Smart App Control may have blocked it)'
        Start-WithSignedPython 'the downloaded uv does not run here'
    }
    Write-Output "STATUS uv OK ($UvVersion, the studio's own copy)"
}

# Everything uv downloads or caches stays in the studio data folder
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Data 'python'
$env:UV_CACHE_DIR = Join-Path $Data 'uv-cache'
$env:UV_PYTHON_PREFERENCE = 'only-managed'
$env:UV_NO_CONFIG = '1'
$env:REEL_STUDIO_UV = $Uv
$env:REEL_STUDIO_DATA = $Data
$env:REEL_STUDIO_PYTHON = $PyRequest
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'

& $Uv python find $PyRequest *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Output 'STATUS python: getting the studio its own Python 3.12 (about 30 MB, one time)'
    # --no-bin: no python.exe in %USERPROFILE%\.local\bin; --no-registry: nothing in the Windows registry
    & $Uv python install --no-bin --no-registry $PyRequest *> $null
    if ($LASTEXITCODE -ne 0) {
        & $Uv python install --no-bin --no-registry $PyRequest
        if ($LASTEXITCODE -ne 0) { Stop-Missing 'python' 'uv could not download Python 3.12: check the internet connection and run it again' }
    }
    & $Uv python find $PyRequest *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Output "STATUS python: the studio's own Python was downloaded but cannot be started here (Windows is blocking it)"
        Start-WithSignedPython 'the downloaded Python does not start here'
    }
    Write-Output "STATUS python OK (3.12, the studio's own copy)"
}

& $Uv run --quiet --no-project --python $PyRequest (Join-Path $Here 'start.py') @StudioArgs
exit $LASTEXITCODE
