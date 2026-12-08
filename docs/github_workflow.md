# GitHub workflow for the team

## One-time: publish the project (one person)
```powershell
cd <project folder>
git init -b main
git config user.name "Your Name"
git config user.email "you@example.com"
git add .
git status                      # CHECK: no venv/, .env, .pem, *.db in the list
git commit -m "Initial CloudHawk project"
```
On github.com: **New repository** -> name `CloudHawk` -> Private -> do NOT add README/.gitignore -> Create.
```powershell
git remote add origin https://github.com/<your-username>/CloudHawk.git
git push -u origin main
```
A browser window asks you to sign in (Git Credential Manager). GitHub does not accept your password in the terminal.
Add teammates: repo -> Settings -> Collaborators.

## Teammates
```powershell
git clone https://github.com/<owner>/CloudHawk.git
cd CloudHawk
git checkout -b member1-monitoring      # member2-ml  /  member3-backend
```

## Daily routine
```powershell
git pull origin main                    # get teammates' latest work
# ...edit your own folder...
python -m pytest -q tests
git add <files>
git commit -m "monitoring: add packet loss metric"
git push -u origin member1-monitoring
```
Then on GitHub: **Compare & pull request** -> a teammate reviews -> **Merge**. The CI check (Actions tab) must be green.

## Rules
- Work on your own branch, never push straight to `main`.
- Each member owns different folders. `common/schemas.py` changes only with team agreement.
- Never commit `.env`, `.pem`, AWS keys or databases (.gitignore protects you, but check `git status`).
- If a key leaks: delete/rotate it in AWS immediately. Removing it from git later is NOT enough.

## Protect main (recommended)
Repo -> Settings -> Branches -> Add rule for `main` -> require a pull request and require status checks (tests, docker) to pass.
