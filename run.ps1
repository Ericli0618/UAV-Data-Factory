param(
    [string]$ComfyPath = "",
    [string]$PythonPath = ""
)

$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = $null

# Prefer the bundled runtime. Windows may have py.exe installed even when the
# launcher has no registered Python environment, so merely finding py.exe is
# not sufficient.
$candidates = @()

if ($PythonPath) {
    $candidates += $PythonPath
}

if ($ComfyPath) {
    $candidates += (Join-Path $ComfyPath "python_embeded\python.exe")
    $candidates += (Join-Path $ComfyPath "python_embedded\python.exe")
    $candidates += (Join-Path $ComfyPath "venv\Scripts\python.exe")
}

# Common layouts when this folder is placed inside or next to ComfyUI portable.
$candidates += @(
    (Join-Path $project "python_embeded\python.exe"),
    (Join-Path $project "..\python_embeded\python.exe"),
    (Join-Path $project "..\ComfyUI_windows_portable\python_embeded\python.exe"),
    (Join-Path $project "..\ComfyUI\venv\Scripts\python.exe"),
    "C:\Users\Ericli\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
)

foreach ($name in @("python", "python3", "py")) {
    $command = Get-Command $name -ErrorAction SilentlyContinue
    if ($command) {
        $candidates += $command.Source
    }
}

foreach ($candidate in ($candidates | Select-Object -Unique)) {
    if (-not (Test-Path -LiteralPath $candidate)) {
        continue
    }
    try {
        & $candidate -c "import sys; assert sys.version_info >= (3, 10)" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $python = $candidate
            break
        }
    }
    catch {
        # Try the next runtime.
    }
}

if (-not $python) {
    throw "Python 3.10+ was not found. Install Python or configure its path in run.ps1."
}

Set-Location -LiteralPath $project
Write-Host "Using Python: $python"
& $python -m app.server
