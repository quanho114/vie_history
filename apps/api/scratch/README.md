# Scratch

Local development helpers and one-off inspection scripts.

Rules:

- Do not put application runtime logic here.
- Move reusable maintenance commands to root `scripts/`.
- Do not rely on scratch scripts from tests, API routes, workers, or agents.
- Prefer explicit environment variables and dry-run modes for destructive
  helpers.

