# One-time build setup. The packaged app runs the model offline.
$ErrorActionPreference = 'Stop'
$model = Join-Path $PSScriptRoot 'rvm_mobilenetv3_fp32.onnx'
$expected = '88D4531297118F595BF2FD60F6F566AEC2E559393802D1F436C380F0CBBD2828'
if ((Test-Path -LiteralPath $model) -and (Get-FileHash -LiteralPath $model).Hash -eq $expected) {
    return
}
$download = "$model.download"
try {
    Invoke-WebRequest -Uri 'https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx' -OutFile $download
    if ((Get-FileHash -LiteralPath $download).Hash -ne $expected) {
        throw 'The downloaded matting model did not match the expected SHA-256.'
    }
    Move-Item -LiteralPath $download -Destination $model -Force
} finally {
    if (Test-Path -LiteralPath $download) { Remove-Item -LiteralPath $download }
}
