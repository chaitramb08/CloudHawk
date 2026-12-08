# One-time setup (Windows PowerShell). Run from the CloudHawk folder:  .\setup.ps1
python -m venv venv
.\venv\Scripts\python.exe -m pip install --upgrade pip
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe verify_setup.py
Write-Host "`nSetup finished. Next:  .\start_cloudhawk.ps1" -ForegroundColor Green
