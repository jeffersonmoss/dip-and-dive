# Removes Dip'n'Dive from this computer. Your history and transcripts in "Dip and Dive" are kept.
param([switch]$Yes)
$app = Join-Path $env:LOCALAPPDATA 'Dip and Dive'
$user = Join-Path $env:USERPROFILE 'Dip and Dive'
Write-Host "`nThis removes Dip'n'Dive, its sign-in to Codex and its saved web pages."
Write-Host "Your history and transcripts in `"$user`" are kept. Claude and Codex themselves are not touched."
if (-not $Yes) { if ((Read-Host 'Remove it? Type yes') -ne 'yes') { Write-Host 'Nothing was changed.'; exit 0 } }
$py = "$app\env\Scripts\python.exe"
if ((Test-Path $py) -and (Test-Path "$app\app\run_helper.py")) {
  & $py "$app\app\run_helper.py" stop
  if ($LASTEXITCODE -ne 0) { Write-Host 'The helper could not be stopped. Restart the computer and try again.'; exit 1 }
}
Remove-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'Dip and Dive' -ErrorAction SilentlyContinue
foreach ($part in 'app', 'bin', 'cache', 'data', 'env', 'python', 'config.json') { Remove-Item "$app\$part" -Recurse -Force -ErrorAction SilentlyContinue }
Remove-Item "$user\Extension" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item "$user\Queue" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item "$user\Uninstall Dip and Dive.cmd" -Force -ErrorAction SilentlyContinue
foreach ($d in $app, $user) { if ((Test-Path $d) -and -not (Get-ChildItem $d -Force)) { Remove-Item $d -Force } }
if (Test-Path "$app\env") { Write-Host "Some files are still in use. Delete this folder after a restart: $app" }
Write-Host "`nRemoved. Last step: in Chrome, open chrome://extensions and click Remove under Dip'n'Dive.`n"
