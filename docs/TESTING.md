# Run the checks

The tests use fictional records. The demo-mode tests need no OpenAI key. The live evaluation uses your configured key and records estimated API costs.

## What to look for

| Area | Verified behavior |
| --- | --- |
| Accounts and organizations | The API checks five roles. Two tenants can use the same email with different passwords and roles. Sign-in stays in the selected workspace, and an account cannot open another organization's records or policy sources. |
| Documents and supplier comparisons | PDF, TXT, and Markdown quotes enter the same workflow. The tests cover missing terms, conflicting prices across pages, unexpected totals, and instructions that are excluded before the model reads the quote. |
| Policy and approvals | The reviewer can inspect an exact passage, return a request or quote for changes, and approve one eligible quote. Publishing a policy during an open review requires a fresh analysis. |
| Orders and recovery | Repeating a confirmation returns its original order. Cancelling returns the request to draft, and a replacement requires fresh approval. A failed workflow resumes from its saved step. Search refresh keeps existing entries if the model is temporarily unavailable. |

## Browser tests

Start the app with Docker Compose. From the `frontend` directory, run:

```powershell
npm ci
npx playwright install chromium
npm run build
npm run test:e2e
```

The browser tests run against [the local app](http://127.0.0.1:8188). They create synthetic requests and knowledge documents while exercising the visible workflow. Set `RIVET_BROWSER_URL` to point at a different local app instance.

The browser scenarios live in `frontend/e2e/`. GitHub Actions runs them in demo mode and also checks that the web proxy recovers after Compose replaces the API container.

## Backend tests

Install Python 3.14. Run the suite against a separate PostgreSQL database so the tests can create and update records without changing the demo workspace.

Run `python -m pytest -q tests/unit` with `AI_MODE=demo` for a quick check without PostgreSQL. The full command below also runs `tests/integration`, including the shared database setup in `tests/integration/conftest.py`.

```powershell
docker compose exec db createdb -U rivet rivet_test
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
$env:AI_MODE = 'demo'
$env:RIVET_RUN_POSTGRES_TESTS = '1'
$env:DATABASE_URL = 'postgresql://rivet_app:rivet-app-local@127.0.0.1:55438/rivet_test'
$env:BOOTSTRAP_DATABASE_URL = 'postgresql://rivet:rivet-local@127.0.0.1:55438/rivet_test'
.\.venv\Scripts\python -m pytest -q
```

## Offline AI evaluation

The same harness runs without an API key. It uses the fixture parser and hashed embeddings, so it checks the application logic and controls but not model quality. Write the output to a separate folder so the committed live report stays intact:

```powershell
docker compose exec db createdb -U rivet rivet_demo_eval
$env:AI_MODE = 'demo'
$env:DATABASE_URL = 'postgresql://rivet_app:rivet-app-local@127.0.0.1:55438/rivet_demo_eval'
$env:BOOTSTRAP_DATABASE_URL = 'postgresql://rivet:rivet-local@127.0.0.1:55438/rivet_demo_eval'
.\.venv\Scripts\python -m evaluation.run --output test-results/evaluation-offline
```

## Live AI evaluation

Use the same virtual environment and keep your OpenAI key and model in the local `.env`. Run these commands from the project root:

```powershell
docker compose exec db createdb -U rivet rivet_eval
$env:AI_MODE = 'openai'
$env:DATABASE_URL = 'postgresql://rivet_app:rivet-app-local@127.0.0.1:55438/rivet_eval'
$env:BOOTSTRAP_DATABASE_URL = 'postgresql://rivet:rivet-local@127.0.0.1:55438/rivet_eval'
.\.venv\Scripts\python -m evaluation.run
```

The run writes [a readable report](../evaluation/RESULTS.md) and [machine-readable results](../evaluation/results.json). Add `--output test-results/evaluation-live` to keep the earlier report in place. The offline command can likewise write to `test-results/evaluation-offline`. Use `docker compose port db 5432` to check the published port before setting the two database URLs.
