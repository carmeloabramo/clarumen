## What and why

<!-- What does this change, and what problem does it solve? Link the issue if there is one. -->

## How it was tested

<!-- Commands you ran, and what you checked by hand. -->

## Checklist

- [ ] Backend: `pytest` and `ruff check` pass (`cd backend`)
- [ ] Frontend: `npm run build` passes (`cd frontend`)
- [ ] A schema change comes with a migration that has a `downgrade()`, and `docs/02-data-model.md` names the new head
- [ ] A prompt change lands as a new migration, not an edit to `services/seed.py`
- [ ] New UI strings are in all four locale files
- [ ] Docs updated where behaviour changed
