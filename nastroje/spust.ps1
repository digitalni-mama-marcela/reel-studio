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
# is ON this launcher does not use uv at all. It gets the SIGNED Python 3.12 for this Windows user only (no admin
# rights, into <data>\python-podepsany): first as a plain zip (the Python Software Foundation's NuGet package, checked
# against a SHA-256 and then by the signature of its programs), and only when that fails with the python.org installer
# (signature checked before it runs). start.py then builds the studio from it with older, widely used libraries. The same route is the safety net when the studio's own uv or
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
# The same Python as a plain zip: the NuGet package "python", published by the Python Software Foundation. No installer,
# no entry in Windows, no Package Cache, nothing for a half-finished earlier install to get in the way of. Everything in
# it is signed by the Python Software Foundation (checked 1 Dec 2026: 33 programs and libraries, the 6 unsigned files
# are pip's launcher stubs, which the studio never starts). 14,515,433 bytes, the same from both addresses.
# Added after a real PC (a student, 1 Dec 2026) failed in the python.org installer with code 3 (0x80070003, core.msi missing
# from the Package Cache): the same version of that installer, run again, only repairs the earlier install it finds.
# The installer stays as the second way.
$SignedPyZipUrls = @("https://api.nuget.org/v3-flatcontainer/python/${SignedPyVersion}/python.${SignedPyVersion}.nupkg",
                     "https://www.nuget.org/api/v2/package/python/${SignedPyVersion}")
$SignedPyZipSha256 = '0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8'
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

function Test-PyComplete([string]$Py) {
    # What the studio build needs besides starting: TLS (pip downloads), ctypes, sqlite, and venv with its bundled pip.
    # Each of these loads signed libraries from the Python folder, so a blocked one shows up here and not half way
    # through the build.
    try {
        & $Py -c 'import ssl, ctypes, sqlite3, venv, ensurepip' *> $null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}

function Get-Sha256Cmdlet([string]$Path) {
    # Three ways, because each one fails somewhere: Get-FileHash is a script in Windows PowerShell 5.1 and does not run
    # when a session is forced into Constrained Language Mode (the CI test does that; a real Smart App Control trusts
    # Microsoft's own scripts); .NET method calls are not allowed in that mode at all; certutil is a Windows program
    # signed by Microsoft and works everywhere.
    try {
        $h = Get-FileHash -LiteralPath $Path -Algorithm SHA256 -ErrorAction Stop
        if ($h -and $h.Hash) { return [string]$h.Hash }
    } catch { }
    try {
        $out = @(& certutil.exe -hashfile $Path SHA256 2> $null)
        foreach ($line in $out) {
            $clean = ([string]$line).Replace(' ', '').Trim()
            if ($clean -match '^[0-9a-fA-F]{64}$') { return $clean }
        }
    } catch { }
    return (Get-Sha256 $Path)
}

function Remove-Tree([string]$Path) {
    # Deletes a file or folder. When Windows or an antivirus still holds something in it, the folder is renamed out of
    # the way instead, so the next step finds the place free.
    if (-not (Test-Path -LiteralPath $Path)) { return }
    for ($try = 1; $try -le 3; $try++) {
        Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction SilentlyContinue
        if (-not (Test-Path -LiteralPath $Path)) { return }
        Start-Sleep -Seconds 2
    }
    $stamp = Get-Date -Format 'yyyyMMddHHmmss'
    Rename-Item -LiteralPath $Path -NewName ((Split-Path -Leaf $Path) + '.old-' + $stamp) -ErrorAction SilentlyContinue
}

function Write-LogTail([string]$Path) {
    # The interesting lines of the installer log, printed right here: the customer cannot open files outside the folder
    # of her Claude session, so nobody should have to find or send the log. These lines are what Marcela needs.
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        Write-Output "LOG the installer wrote no log ($Path)"
        return
    }
    try {
        $all = @(Get-Content -LiteralPath $Path -ErrorAction Stop)
        $hits = @($all | Select-String -Pattern 'error|fail|0x8|exit code|already|related|resolve|package cache|repair' | ForEach-Object { $_.Line })
        if ($hits.Count -eq 0) { $hits = $all }
        $hits | Select-Object -Last 25 | ForEach-Object { Write-Output ('LOG ' + $_.Trim()) }
    } catch { Write-Output "LOG the log could not be read ($Path)" }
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

function Install-SignedPythonZip {
    # The signed Python as a plain zip: no installer, nothing registered in Windows. Sets $script:SignedPy when it works.
    # When it does not, it says why in one STATUS line, leaves nothing half done behind and the installer way takes over.
    $zip = Join-Path $Data "python-${SignedPyVersion}.zip"
    $unpack = Join-Path $Data 'python-podepsany.unpack'
    foreach ($left in @($zip, $unpack)) { Remove-Tree $left }
    $ok = $false
    foreach ($url in $SignedPyZipUrls) {
        for ($try = 1; $try -le 2 -and -not $ok; $try++) {
            if ($try -gt 1) {
                Write-Output "STATUS python: the download did not finish, trying again (attempt $try of 2)"
                Start-Sleep -Seconds 3
            }
            $ok = (Save-Download $url $zip)
            if ($ok) { $ok = ((Get-Item -LiteralPath $zip).Length -gt 10000000) }
            if ((-not $ok) -and (Test-Path -LiteralPath $zip)) { Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue }
        }
        if ($ok) { break }
    }
    if (-not $ok) {
        Write-Output 'STATUS python: the zip could not be downloaded (nuget.org not reachable?)'
        return
    }
    $hash = Get-Sha256Cmdlet $zip
    if ((-not $hash) -or ($hash -ne $SignedPyZipSha256)) {
        Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
        Write-Output "STATUS python: the zip did not pass its checksum (computed: $hash), so it was not used"
        return
    }
    New-Item -ItemType Directory -Force -Path $unpack | Out-Null
    $tools = Join-Path $unpack 'tools'
    # Windows' own tar.exe (bsdtar) reads zip files in a second. Found by its full path on purpose: a plain "tar" in the PATH
    # is very often the GNU tar of Git for Windows, which Claude Code needs on Windows, and that one cannot read a zip.
    # Expand-Archive is the slower second choice (about a minute for the 1300 files).
    $tar = $null
    if ($env:SystemRoot) {
        $bsd = Join-Path $env:SystemRoot 'System32\tar.exe'
        if (Test-Path -LiteralPath $bsd -PathType Leaf) { $tar = $bsd }
    }
    if ($tar) { & $tar -xf $zip -C $unpack 2> $null }
    if (-not (Test-Path -LiteralPath (Join-Path $tools 'python.exe') -PathType Leaf)) {
        try { Expand-Archive -LiteralPath $zip -DestinationPath $unpack -Force -ErrorAction Stop } catch { }
    }
    Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
    if (-not (Test-Path -LiteralPath (Join-Path $tools 'python.exe') -PathType Leaf)) {
        Remove-Tree $unpack
        Write-Output 'STATUS python: the zip could not be unpacked'
        return
    }
    # A leftover folder of an earlier try (the installer, or a cut-off unpack) is cleared away first
    Remove-Tree $SignedPyDir
    $moved = $false
    for ($try = 1; $try -le 5 -and -not $moved; $try++) {
        if ($try -gt 1) { Start-Sleep -Seconds 3 }
        Move-Item -LiteralPath $tools -Destination $SignedPyDir -ErrorAction SilentlyContinue
        $moved = (Test-Path -LiteralPath (Join-Path $SignedPyDir 'python.exe') -PathType Leaf)
    }
    Remove-Tree $unpack
    if (-not $moved) {
        Write-Output "STATUS python: the unpacked Python could not be moved into $SignedPyDir"
        return
    }
    $py = Join-Path $SignedPyDir 'python.exe'
    $dll = Join-Path $SignedPyDir 'python312.dll'
    $sigOk = $false
    $runs = $false
    # A freshly written program may fail to start for a few seconds while Windows or an antivirus checks it. Wait and retry.
    for ($try = 1; $try -le 5 -and -not $runs; $try++) {
        if ($try -gt 1) {
            Write-Output "STATUS python: the new Python does not start yet, waiting and trying again (attempt $try of 5)"
            Start-Sleep -Seconds 6
        }
        if (-not $sigOk) { $sigOk = ((Test-PsfSigned $py) -and (Test-PsfSigned $dll)) }
        if ($sigOk) { $runs = ((Test-PyRuns $py) -and (Test-PyComplete $py)) }
    }
    if (-not $runs) {
        Write-Output "STATUS python: the zip Python cannot be used here (PSF signature valid: $sigOk, starts: $runs)"
        Remove-Tree $SignedPyDir
        return
    }
    try { Set-Content -LiteralPath (Join-Path $SignedPyDir 'zdroj.txt') -Value "python $SignedPyVersion from the NuGet zip, sha256 $SignedPyZipSha256" -ErrorAction Stop } catch { }
    $script:SignedPy = $py
}

function Install-SignedPythonInstaller {
    # The python.org installer, the second way. Downloads it, runs it only when its signature is the Python Software
    # Foundation's, installs for this Windows user into the studio folder (no admin, no PATH change, no launcher, no
    # shortcuts). Sets $script:SignedPy; ends the script with a clear line when it cannot.
    Write-Output 'STATUS python: getting the signed Python 3.12 from python.org (about 27 MB, one time, only for this Windows user, no admin rights)'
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
        Write-LogTail $log
        $hint = ''
        if ($proc.ExitCode -eq 3) { $hint = ' Code 3 means an earlier Python 3.12.10 from python.org is half installed on this PC and its files are missing from the Package Cache; do not try to repair it by hand.' }
        Stop-Missing 'python' "both ways to get the signed Python failed: the zip (see the STATUS lines above) and the python.org installer, which ended with code $($proc.ExitCode).${hint} The LOG lines above are what Marcela needs: put them in the message to her, the customer does not have to find any file. Do NOT turn Smart App Control off"
    }
    $py = Join-Path $SignedPyDir 'python.exe'
    $exists = Test-Path -LiteralPath $py -PathType Leaf
    $sigOk = $false
    $runs = $false
    # A freshly written program may fail to start for a few seconds while Windows or an antivirus checks it (seen on a
    # real PC on 30 Nov 2026: a just-downloaded Python did not start, then did). Wait and retry before giving up.
    for ($try = 1; $try -le 5 -and -not $runs; $try++) {
        if ($try -gt 1) {
            Write-Output "STATUS python: the new Python does not start yet, waiting and trying again (attempt $try of 5)"
            Start-Sleep -Seconds 6
        }
        $exists = Test-Path -LiteralPath $py -PathType Leaf
        if ($exists -and -not $sigOk) { $sigOk = Test-PsfSigned $py }
        if ($sigOk) { $runs = Test-PyRuns $py }
    }
    if (-not $runs) {
        Write-LogTail $log
        Stop-Missing 'python' "the signed Python was installed but cannot be used (python.exe present: $exists, PSF signature valid: $sigOk, starts: $runs, installer code: $($proc.ExitCode)). The LOG lines above are what Marcela needs: put them in the message to her, the customer does not have to find any file. Do NOT turn Smart App Control off"
    }
    $script:SignedPy = $py
}

function Install-SignedPython {
    # The signed Python for this Windows user, into the studio folder. First as a plain zip, then, when that does not
    # work here, with the python.org installer. REEL_STUDIO_PODEPSANY_BEZ_ZIPU=1 (tests) goes straight to the installer.
    try { New-Item -ItemType Directory -Force -Path $Data | Out-Null } catch { Stop-Missing 'python' "could not create $Data" }
    if (-not $env:REEL_STUDIO_PODEPSANY_BEZ_ZIPU) {
        Write-Output 'STATUS python: getting the signed Python 3.12 as a zip (about 15 MB, one time, only for this Windows user, no admin rights, no installer)'
        Install-SignedPythonZip
        if ($script:SignedPy) { return }
        Write-Output 'STATUS python: the zip way did not work on this PC, trying the python.org installer instead'
    }
    Install-SignedPythonInstaller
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
