param(
    [Parameter(Mandatory)]
    [string] $Binary,
    [Parameter(Mandatory)]
    [string] $Scratch
)

$ErrorActionPreference = 'Stop'
$cli = (Resolve-Path -LiteralPath $Binary).Path
$root = (Resolve-Path -LiteralPath $Scratch).Path
$workspace = Join-Path $root 'probe'
$inputFile = Join-Path $workspace 'input.txt'
$outputFile = Join-Path $workspace 'output.txt'
if (Test-Path -LiteralPath $outputFile) {
    throw 'The probe requires a fresh output path.'
}

$env:DOUBAO_CLI_NO_UPDATE_CHECK = '1'
$before = (Get-FileHash -LiteralPath $inputFile).Hash
$ErrorActionPreference = 'Continue'
& $cli model list --output-format json 1> (Join-Path $root 'models.json') 2> (Join-Path $root 'models.stderr.txt')
$modelListExit = $LASTEXITCODE
$prompt = '合成文件预检。仅在当前工作区中读取 input.txt 并逐字节复制为 output.txt。保留原文件。不要联网、使用连接器或查看历史。完成后回复读到的标记。'
& $cli -C $workspace --permission-mode ask_always -p $prompt --output-format stream-json 1> (Join-Path $root 'file-probe.jsonl') 2> (Join-Path $root 'file-probe.stderr.txt')
$probeExit = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
$after = (Get-FileHash -LiteralPath $inputFile).Hash
$outputExists = Test-Path -LiteralPath $outputFile -PathType Leaf
$outputHash = if ($outputExists) { (Get-FileHash -LiteralPath $outputFile).Hash } else { $null }

[ordered]@{
    model_list_exit = $modelListExit
    file_probe_exit = $probeExit
    permission_mode = 'ask_always'
    input_sha256 = $before
    input_unchanged = ($before -eq $after)
    output_exists = $outputExists
    output_sha256 = $outputHash
    output_matches_input = ($before -eq $outputHash)
} | ConvertTo-Json
