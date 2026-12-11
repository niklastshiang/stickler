# Microsoft's Windows App Runtime 2.7.2 (x64), which the framework-dependent Windows app needs
# (SPEC.md, module `win-package`, Task 336). The installer (win/installer/Stickler.iss) does the
# same on a user's PC; this script is for CI, where win.yml starts the built app:
#
#   powershell -File scripts/win_runtime.ps1 -Check     exit 0 when the runtime is registered for
#                                                        this user, 1 when not; installs nothing
#   powershell -File scripts/win_runtime.ps1            installs it when missing, as the installer does
#
# The same pins as the installer: the download's SHA-256 (Microsoft publishes none) and the
# signature (valid, signer Microsoft Corporation).
param([switch]$Check)
$ErrorActionPreference = 'Stop'
$url = 'https://aka.ms/windowsappsdk/2.7/2.7.2/windowsappruntimeinstall-x64.exe'
$sha256 = '868f590fb7c3d714f00de4131b2c2b7108147fe3f52e4c6cb00a343918305f4f'

function Test-Runtime {
    $min = [version]'2.7.2.0'
    function Has($name) { @(Get-AppxPackage -Name $name | Where-Object { $_.Architecture -eq 'X64' -and $_.Version -ge $min }).Count -gt 0 }
    (Has 'Microsoft.WindowsAppRuntime.2') -and (Has 'Microsoft.WinAppRuntime.DDLM.2.*-x6')
}

if (Test-Runtime) { Write-Host 'The Windows App Runtime 2.7.2 or newer is registered for this user.'; exit 0 }
if ($Check) { Write-Host 'The Windows App Runtime 2.7.2 is not registered for this user.'; exit 1 }
$file = Join-Path $env:RUNNER_TEMP 'WindowsAppRuntimeInstall-x64.exe'
# A runner's download is cut off now and then: three tries, 10 s apart.
foreach ($try in 1..3) {
    try { Invoke-WebRequest -Uri $url -OutFile $file -UseBasicParsing; break }
    catch { if ($try -eq 3) { throw }; Write-Host "Download try $try failed: $($_.Exception.Message)"; Start-Sleep -Seconds 10 }
}
if ((Get-FileHash $file -Algorithm SHA256).Hash.ToLower() -ne $sha256) { throw 'the runtime installer is not the pinned file' }
$signature = Get-AuthenticodeSignature -LiteralPath $file
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch '(^|, )CN=Microsoft Corporation(,|$)') {
    throw "the runtime installer is not signed by Microsoft ($($signature.Status))"
}
$p = Start-Process $file -ArgumentList '--quiet' -Wait -PassThru
Write-Host ("Microsoft's installer ended with exit code {0} (0x{0:x})" -f $p.ExitCode)
if (-not (Test-Runtime)) { throw 'the runtime is not registered after its installer ran' }
Write-Host 'The Windows App Runtime 2.7.2 is installed.'
