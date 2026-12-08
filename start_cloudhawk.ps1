# Starts backend + collector + sample fleet + dashboard, each in its own window.
$root = $PSScriptRoot
$py = Join-Path $root "venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Write-Host "Run .\setup.ps1 first." -ForegroundColor Red; exit 1 }
function Launch($title, $cmd) {
    Start-Process powershell -ArgumentList "-NoExit","-Command","`$host.UI.RawUI.WindowTitle='$title'; cd '$root'; $cmd"
}
Launch "CloudHawk backend"   "& '$py' -m uvicorn backend.main:app --port 8000"
Start-Sleep -Seconds 5
Launch "CloudHawk collector" "& '$py' -m monitoring.collector --instance-id local_server"
Launch "CloudHawk sample fleet" "& '$py' -m simulation.sample_fleet --count 2"
Launch "CloudHawk dashboard" "& '$py' -m streamlit run dashboard/app.py"
Write-Host "Dashboard opens at http://localhost:8501  (API docs: http://localhost:8000/docs)" -ForegroundColor Green
