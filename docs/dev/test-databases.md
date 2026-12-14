# Fast local test databases (ARC.39)

A fresh test database runs the whole migration chain (about 35 s on an idle Mac, 25-30 minutes seen under parallel load). Every worktree and
agent with its own `MPMV_TEST_DB_NAME` pays that once. To pay it once per machine instead:

```sh
make test-db-template                      # migrates test_mpmv_template (slow, once)
export MPMV_TEST_DB_TEMPLATE=1             # opt in, in your shell
MPMV_TEST_DB_NAME=test_mpmv_<branch> make test   # a missing database is cloned in seconds
```

- The template carries a fingerprint in its database comment: a hash of every
  `apps/*/migrations/*.py` (name and content), the modules behind the `post_migrate` receivers
  (`SEEDING_SOURCES` in `tests/db_template.py`: roles, groups, locales, workflows), `uv.lock`, and
  the Python and Django versions. Data migrations that read the environment (`MPMV_LANGUAGES`,
  the operator) get what the environment of `make test-db-template` gave them.
- Every opt-in session drops the per-worktree database if it exists and clones the template again
  (seconds), when the template exists and its fingerprint equals the current tree; the clone is
  dropped at the end of the session. A kept database is never reused: transactional tests flush
  the rows data migrations seeded. Otherwise (no template, stale template, `--create-db`, server
  unreachable, a refused name) pytest-django creates the database as before and a warning says why.
- After a new or changed migration the template is stale and ignored. Run
  `make test-db-template` again (it rebuilds only when the fingerprint differs; concurrent builds
  wait for each other).
- An `apps/<app>/apps.py` or `apps/<app>/signals.py` that connects a `post_migrate` receiver must
  be listed in `SEEDING_SOURCES`: `tests/unit/test_db_template.py::test_seeding_sources_exist_and_cover_every_post_migrate_receiver`
  fails otherwise, in CI too, even though CI never uses the template.
- Safety: only names `test_` plus letters, digits, `_` or `-` are accepted; no other database is touched.
- CI never uses it: the hook is off unless `MPMV_TEST_DB_TEMPLATE=1`, and also off whenever `CI`
  is set.
