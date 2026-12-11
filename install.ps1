# Installs Dip'n'Dive on Windows 10 or 11. Run it again to update or repair.
#   irm https://raw.githubusercontent.com/jeffersonmoss/dip-and-dive/main/install.ps1 | iex
# Everything goes into "%LOCALAPPDATA%\Dip and Dive" and "Dip and Dive" in your user folder. No administrator rights are needed.

function Install-DipAndDive {
  param([string]$Here)
  $ErrorActionPreference = 'Stop'
  $ProgressPreference = 'SilentlyContinue'   # the progress bar makes downloads many times slower in Windows PowerShell
  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
  $repo = 'jeffersonmoss/dip-and-dive'
  $uvVersion = '0.13.14'
  $uvHash = '6590eab7ee7abf178b34ac8213e3b9ecff61c79c04a4f84cc381481cd0269113'
  $app = Join-Path $env:LOCALAPPDATA 'Dip and Dive'
  $work = Join-Path ([IO.Path]::GetTempPath()) ('dip-and-dive-install-' + [Guid]::NewGuid().ToString('N'))
  $saved = @{}

  function Run([string]$exe, [string[]]$list) {
    & $exe @list
    if ($LASTEXITCODE -ne 0) { throw "A step of the installation failed ($([IO.Path]::GetFileName($exe)), code $LASTEXITCODE)." }
  }

  Write-Host "`nInstalling Dip'n'Dive`n"
  New-Item -ItemType Directory -Force $work | Out-Null
  try {
    if ($Here -and (Test-Path "$Here\helper\run_helper.py") -and (Test-Path "$Here\extension\manifest.json")) {
      $src = $Here
    } else {
      Write-Host "  Downloading Dip'n'Dive..."
      Invoke-WebRequest -UseBasicParsing "https://github.com/$repo/archive/refs/heads/main.zip" -OutFile "$work\source.zip"
      Expand-Archive "$work\source.zip" "$work\source"
      $src = (Get-ChildItem "$work\source" -Directory | Select-Object -First 1).FullName
    }

    New-Item -ItemType Directory -Force "$app\bin" | Out-Null
    $uv = "$app\bin\uv.exe"
    $py = "$app\env\Scripts\python.exe"
    # An update replaces files the running helper has open, so it is stopped first.
    if ((Test-Path $py) -and (Test-Path "$app\app\run_helper.py")) { Run $py @("$app\app\run_helper.py", 'stop') }

    $have = ''
    if (Test-Path $uv) { $have = ((& $uv --version) -split ' ')[1] }
    if ($have -ne $uvVersion) {
      Invoke-WebRequest -UseBasicParsing "https://github.com/astral-sh/uv/releases/download/$uvVersion/uv-x86_64-pc-windows-msvc.zip" -OutFile "$work\uv.zip"
      if ((Get-FileHash "$work\uv.zip" -Algorithm SHA256).Hash -ne $uvHash) { throw 'The download was damaged. Please run this again.' }
      Expand-Archive "$work\uv.zip" "$work\uv"
      Copy-Item (Get-ChildItem "$work\uv" -Recurse -Filter uv.exe | Select-Object -First 1).FullName $uv -Force
    }
    $settings = @{ UV_NO_CONFIG = '1'; UV_PYTHON_INSTALL_DIR = "$app\python"; UV_CACHE_DIR = "$app\cache"; UV_PYTHON_PREFERENCE = 'only-managed'; PYTHONUTF8 = '1'; PYTHONDONTWRITEBYTECODE = '1' }
    foreach ($k in $settings.Keys) { $saved[$k] = [Environment]::GetEnvironmentVariable($k); Set-Item "env:$k" $settings[$k] }

    Write-Host '  Downloading Python and the tools it needs (about 200 MB)...'
    # The Intel build also runs on ARM computers, where some of the tools have no version of their own.
    $python = 'cpython-3.13-windows-x86_64-none'
    Run $uv @('python', 'install', '--quiet', '--no-bin', '--no-registry', $python)
    if (-not (Test-Path $py)) { Run $uv @('venv', '--quiet', '--clear', '--python', $python, "$app\env") }
    Run $uv @('pip', 'sync', '--quiet', '--require-hashes', '--only-binary', ':all:', '--python', $py, "$src\helper\requirements.txt")
    Remove-Item "$app\cache" -Recurse -Force -ErrorAction SilentlyContinue
    Run $py @("$src\installer\setup_app.py", $src, $app)
    Write-Host "`nDone.`n"
  } catch {
    Write-Host "`nDip'n'Dive was not installed: $($_.Exception.Message)`n" -ForegroundColor Red
    $global:LASTEXITCODE = 1
  } finally {
    foreach ($k in $saved.Keys) { [Environment]::SetEnvironmentVariable($k, $saved[$k]) }
    Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
  }
}

Install-DipAndDive -Here $PSScriptRoot
