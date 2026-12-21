# Arco frontend foundation

Node is required only to develop/build. Production Python serves the committed `mywellife/static/frontend/` files. No CDN, Vibe runtime, copied font or Node service is needed.

```powershell
npm ci --prefix frontend
npm run typecheck --prefix frontend
npm run build --prefix frontend
```

Requires Node 24 (CI) and Python 3.10+. Start Python as documented in the root README, then open `/mywellife/app/` (replace `/mywellife/` with the configured prefix). Login opens the main dashboard at `/mywellife/app/`. A bookmark resumes its requested workspace after login. Task/project/maintenance, goals, summaries, models and modules use the same shell. Original page URLs redirect to the corresponding Arco route. The bookmarked destination resumes after login. Production serves the Arco workspaces and result pages. Module navigation comes from `get_navigation_items()` alongside statistics and model settings.

For development start Python on 127.0.0.1:8000, then `npm run dev --prefix frontend` and open `http://127.0.0.1:5173/mywellife/app/`. Vite proxies the default-prefix API to Python. A custom prefix needs a matching local Vite proxy; production prefix substitution is automatic and verified with `/nested/life/`.

`api/session` intentionally provides a CSRF token over same-origin JSON while both cookies remain HttpOnly and SameSite=Strict. JSON mutations include `csrf_token`. Model settings DTOs expose public configuration and `has_api_key`, never saved keys. Logout revokes the server session. The server resource route confines requests to the generated assets directory and serves the same shell on direct child-page refresh. CSP is unchanged.

`npm run build` also copies installed dependency license notices using `notices.py`. The lockfile pins the full tree. Commit source, lockfile and generated `mywellife/static/frontend/` together; runtime package selection already includes these resources. Register each new Arco component and its matching CSS in src/main.ts. The [performance and compatibility checks](../docs/frontend-validation.md) explain how to measure changes without relaxing the release checks.

## Workbench browser checks

After building, run the following from the repository root with Python Playwright and its Chromium browser installed. The check starts a temporary loopback server, uses synthetic data and exercises both responsive layouts and recovery after a saved change. Set `CHROMIUM_PATH` to choose a compatible browser executable. Set `OUTPUT_DIR` outside the repository for optional screenshots.

```powershell
$env:PYTHONPATH = (Get-Location).Path
python -B test/browser/workbench.py
```
