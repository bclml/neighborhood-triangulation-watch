# Contributing

Thanks for helping. Quick rules:

1. **Privacy is non-negotiable.** No change may store, stream or transmit raw audio, or expose exact node positions outside admin-only views and trusted federation. Pull requests that weaken this will be closed.
2. **Comment for the next person.** Every module starts with a "NOTE FOR CONTRIBUTORS" block explaining *why* it works the way it does. Keep it current when you change behaviour.
3. **Test with the simulator.** `cd server && pytest -q` runs unit tests plus a real-time simulator scenario. For localization changes, include before/after error numbers from the admin Simulator panel in your PR.
4. **Small PRs.** One topic per pull request, with a clear description.

## Where to start

- Wiki: [Developer Guide](../../wiki/Developer-Guide) and [Architecture](../../wiki/Architecture)
- Good first issues: tuning `heatmap.SOURCE_LEVEL_DB`, UI polish, translations, docs

## Code style

- Python: type hints, standard library first, `ruff`-clean.
- TypeScript: strict mode; types for API data live in `server/frontend/src/api.ts` and must match `server/app/engine.py`.

By contributing you agree your work is released under the MIT License.
