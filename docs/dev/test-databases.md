# Fast local test databases (ARC.39)

A fresh test database runs the whole migration chain (25-30 minutes locally). Every worktree and
agent with its own `MPMV_TEST_DB_NAME` pays that once. To pay it once per machine instead:

```sh
make test-db-template                      # migrates test_mpmv_template (slow, once)
export MPMV_TEST_DB_TEMPLATE=1             # opt in, in your shell
MPMV_TEST_DB_NAME=test_mpmv_<branch> make test   # a missing database is cloned in seconds
```

- The template carries a fingerprint in its database comment: a hash of every
  `apps/*/migrations/*.py` (name and content), `uv.lock`, and the Python and Django versions.
- The clone happens only when the per-worktree database is missing, the template exists and its
  fingerprint equals the current tree. Otherwise (no template, stale template, `--create-db`,
  server unreachable) pytest-django creates the database as before.
- After a new or changed migration the template is stale and ignored. Run
  `make test-db-template` again (it rebuilds only when the fingerprint differs).
- With the opt-in, a cloned or existing database is kept between runs (like `--reuse-db`); new
  migrations apply incrementally. Drop it with `DROP DATABASE test_mpmv_<branch>` when not needed.
- Safety: only names starting with `test_` are accepted; no other database is touched.
- CI never uses it: the hook is off unless `MPMV_TEST_DB_TEMPLATE=1`, and also off whenever `CI`
  is set.
