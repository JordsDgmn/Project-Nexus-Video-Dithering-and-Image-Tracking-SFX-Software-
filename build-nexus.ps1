# Assemble the self-contained Windows release from the project runtime.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$runtime = Join-Path $root '.nexus-runtime'
$python = Join-Path $runtime '.venv\Scripts\python.exe'
$build = Join-Path $runtime 'build'
$assets = Join-Path $root 'nexus_models'
$encoder = Join-Path $runtime 'ffmpeg\ffmpeg-9.1-essentials_build'
$env:TEMP = Join-Path $build 'temp'
$env:TMP = $env:TEMP
$env:PYINSTALLER_CONFIG_DIR = Join-Path $build 'cache-v6'
$env:PYTHONDONTWRITEBYTECODE = '1'
New-Item -Path $env:TEMP -ItemType Directory -Force | Out-Null

& (Join-Path $assets 'install-matting.ps1')
$cascades = & $python -B -c "import cv2, onnxruntime, PyInstaller; print(cv2.data.haarcascades)"
if ($LASTEXITCODE -ne 0) { throw 'The Nexus build environment needs OpenCV, ONNX Runtime, and PyInstaller.' }

$buildArgs = @(
    '--onefile', '--windowed', '--noconfirm', '--log-level', 'WARN',
    '--collect-all', 'tkinterdnd2', '--collect-binaries', 'onnxruntime',
    '--add-binary', "$(Join-Path $encoder 'bin\ffmpeg.exe');.",
    '--add-data', "$(Join-Path $encoder 'LICENSE');ffmpeg-license",
    '--add-data', "$(Join-Path $assets '*.onnx');nexus_models",
    '--add-data', "$(Join-Path $assets 'LICENSE');nexus_models",
    '--add-data', "$(Join-Path $assets 'RVM-LICENSE');nexus_models",
    '--name', 'Project Nexus Live Studio v12',
    '--distpath', (Join-Path $runtime 'release'), '--workpath', $build, '--specpath', $build
)
foreach ($name in @('frontalface_default', 'eye_tree_eyeglasses', 'smile', 'frontalcatface_extended')) {
    $cascade = Join-Path $cascades "haarcascade_$name.xml"
    $buildArgs += @('--add-data', "$cascade;cv2/data")
}
& $python -B -m PyInstaller @buildArgs (Join-Path $root 'tracking_app.py')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
