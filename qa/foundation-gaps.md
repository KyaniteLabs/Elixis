# Foundation evidence and remaining gaps

Baseline: `14614aa` on `main`, re-measured 2026-12-04 after the naming and
code-evidence alignment PRs (#172, #173) landed. Host execution: Python 3.12.3,
pytest 7.4.4. Commands run from the repository root with
`--confcutdir=. --rootdir=. -p no:cacheprovider` so a workspace conftest cannot
hijack collection, and with a deliberately closed local LLM endpoint, not
production inference.

| Instrument | Executed result | Limit |
|---|---|---|
| `LLM_PROVIDER=ollama LLM_BASE_URL=http://127.0.0.1:9 python3 -m pytest tests/ -q` | 1091 passed, 165 subtests passed | mocked/closed providers; no model-quality claim |
| `LLM_PROVIDER=ollama LLM_BASE_URL=http://127.0.0.1:9 python3 -m pytest tests/test_architecture_paths.py -q` | 1 passed, 162 subtests passed | identity, schema keys, owners, non-empty pattern matches and full source coverage; not gate adoption |
| `LLM_PROVIDER=ollama LLM_BASE_URL=http://127.0.0.1:9 python3 -m pytest tests/test_http_e2e.py -q` | 3 passed | real loopback HTTP; an explicit fixture replaces the synthesis backend |

## What this change adds

- `qa/architecture-paths.json`: a root owner inventory matched against every
  tracked and un-ignored source path. It carries no authority over branch
  protection; it is evidence that ownership was mapped.
- `tests/test_architecture_paths.py`: the guard that keeps the inventory honest —
  schema keys, owner vocabulary, non-empty pattern matches and no unowned path.

## Still open — not exclusions or adoption

1. **Product then Security:** approve the public descriptions in
   `PRODUCT.md` and `ARCHITECTURE.md`, review exposure, secrets, blast radius and
   rollback, and merge only through Security at the exact head. A local PASS is
   not a hosted CI verdict.
2. **Platform:** the authorized Elixis Forgejo mirror mapping, default SHA and
   visibility are not supplied on this card, so mirror existence, sync and hosted
   execution remain **unknown**, not reconciled success.
3. **FL4WRITE lane:** the exact-head FL4WRITE review leg is parked org-wide
   because the lane's model-plane endpoints refuse connections (measured
   2026-12-03). Restoring it is a model-plane service and spend decision. No
   substitute reviewer is presented as FL4WRITE.

Risk: **4/10** (documentation, inventory and tests only; no runtime, service,
credential, deployment or persisted-state change).
Exposure: tests bind loopback ephemeral ports only; no new service or credential.
Blast radius: repository documentation, owner inventory and tests.
Rollback: revert this PR's commit; no migration or persisted production state.
