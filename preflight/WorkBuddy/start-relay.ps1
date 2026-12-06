$ErrorActionPreference = 'Stop'
$evalRoot = 'C:\eval'
$python = Join-Path $evalRoot 'runtime\python\python.exe'
$node = Join-Path $evalRoot 'runtime\dsh\node.exe'
if (-not (Test-Path -LiteralPath $node)) {
    $node = (Get-Command node.exe -ErrorAction Stop).Source
}
$entryName = 'resources\app.asar.unpacked\cli\dist\codebuddy-lite-wb.mjs'
$roots = @(
    (Join-Path $env:LOCALAPPDATA 'Programs\WorkBuddy'),
    (Join-Path $env:LOCALAPPDATA 'WorkBuddy'),
    (Join-Path $env:ProgramFiles 'WorkBuddy'),
    'D:\WorkBuddy'
)
$registered = Get-ItemProperty 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue |
    Where-Object { $_.DisplayName -like 'WorkBuddy*' } |
    ForEach-Object { $_.InstallLocation }
$entries = foreach ($folder in @($roots + $registered | Where-Object { $_ } | Select-Object -Unique)) {
    if (Test-Path -LiteralPath $folder -PathType Container) {
        $direct = Join-Path $folder $entryName
        if (Test-Path -LiteralPath $direct -PathType Leaf) { Get-Item -LiteralPath $direct }
        Get-ChildItem -LiteralPath (Join-Path $folder 'versions') -Directory -ErrorAction SilentlyContinue |
            ForEach-Object {
                $entry = Join-Path $_.FullName $entryName
                if (Test-Path -LiteralPath $entry -PathType Leaf) { Get-Item -LiteralPath $entry }
            }
    }
}
$entry = $entries | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $entry) { throw 'Install WorkBuddy in the evaluation VM before starting this relay.' }
& $node $entry.FullName --version
if ($LASTEXITCODE -ne 0) { throw 'WorkBuddy bundled headless runtime failed its version probe.' }
$json = @{ node = $node; entry = $entry.FullName } | ConvertTo-Json
[IO.File]::WriteAllText((Join-Path $evalRoot 'workbuddy-runtime.json'), $json, [Text.UTF8Encoding]::new($false))
$relay = Join-Path $PSScriptRoot 'dispatch-codex-vm.py'
& $python -I -B $relay guest-relay
exit $LASTEXITCODE
