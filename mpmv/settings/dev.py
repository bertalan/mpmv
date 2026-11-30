"""Local development on a developer machine (database in an Apple `container`)."""

import os
from pathlib import Path

from .env import ensure_key_file

os.environ.setdefault("DJANGO_SECRET_KEY", "dev-only-insecure-key")
os.environ.setdefault("DATABASE_URL", "postgres://mpmv@127.0.0.1:55432/mpmv")
os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
# Field encryption key (SEC.3): generated once into the user's config directory, outside the
# repository and the database, so local data stays readable across restarts.
if not os.environ.get("MPMV_FIELD_ENCRYPTION_KEYS"):
    _keys = os.environ.get("MPMV_FIELD_ENCRYPTION_KEYS_FILE") or "~/.config/mpmv/dev-field-keys"
    _key_file = Path(_keys).expanduser()
    ensure_key_file(_key_file, key_id="dev")
    os.environ["MPMV_FIELD_ENCRYPTION_KEYS_FILE"] = str(_key_file)
# The vendors' AI provider keys have a keyring of their own (ING.14), generated the same way.
if not os.environ.get("MPMV_AI_KEY_ENCRYPTION_KEYS"):
    _ai_keys = os.environ.get("MPMV_AI_KEY_ENCRYPTION_KEYS_FILE") or "~/.config/mpmv/dev-ai-keys"
    _ai_key_file = Path(_ai_keys).expanduser()
    ensure_key_file(_ai_key_file, key_id="dev-ai")
    os.environ["MPMV_AI_KEY_ENCRYPTION_KEYS_FILE"] = str(_ai_key_file)

from .base import *  # noqa: F403

DEBUG = True

# OPS.5: the technical admin from this machine only (empty would deny everybody).
ADMIN_ALLOWED_NETWORKS = ["127.0.0.1/32", "::1/128"]
ALLOW_SEED = True  # `make seed` (ARC.10)

# The API documentation is open locally (CORE.29).
API_DOCS_PUBLIC = True
