Set-Location $PSScriptRoot\..
$python = Join-Path (Get-Location) ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
	throw "Local venv python not found: $python. Create .venv and install dependencies first."
}

& $python -u server\run_debate_showcase.py --host 127.0.0.1 --port 8780
