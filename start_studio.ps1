param([ValidateRange(1,65535)][int]$Port = 8765)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Push-Location $PSScriptRoot
try {
    $python = (Get-Command python -ErrorAction Stop).Source
    & $python -c "import cv2, fastapi, numpy, PIL, scipy, multipart, pydantic, uvicorn"
    if ($LASTEXITCODE -ne 0) { throw "Missing dependencies. Run: python -m pip install -r requirements.txt" }
    Write-Host "Studio: http://127.0.0.1:$Port  (Ctrl+C to stop)"
    & $python -m retouch_pipeline serve --host 127.0.0.1 --port $Port
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
