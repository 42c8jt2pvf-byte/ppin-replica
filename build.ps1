$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

python -m pip install --upgrade pyinstaller | Out-Host
python -m PyInstaller --noconfirm --clean --windowed `
    --name PPin `
    --hidden-import winsdk.windows.media.ocr `
    --hidden-import winsdk.windows.globalization `
    --hidden-import winsdk.windows.graphics.imaging `
    --hidden-import winsdk.windows.storage `
    main.py | Out-Host

Write-Host "dist\PPin\PPin.exe"
