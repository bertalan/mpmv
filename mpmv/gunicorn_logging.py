"""Gunicorn logger that redacts action link tokens from the access log (CORE.15).

The web role runs gunicorn with `--logger-class mpmv.gunicorn_logging.RedactingLogger`
(deploy/container/entrypoint.sh). Every access log atom the line reads (request line, path,
referer, a header) goes through `redact_secret_paths`, so an emailed link that a mail scanner
prefetches never writes its live token to stdout. The log record's `args` are the same
redacting mapping, so a structured formatter or handler never sees a raw atom either.

The redaction is lazy (CORE.34): gunicorn builds an atom for every request header and environ
variable, but the access log format reads only a few. Redacting them all cost an anonymous
request with 100 hostile headers half a second of CPU; now only the atoms read are redacted.
"""

from collections.abc import Iterator, Mapping
from typing import Any

from gunicorn.glogging import Logger

from mpmv.log_redaction import redact_secret_paths


class RedactedAtoms(Mapping[str, Any]):
    """The access log atoms, redacted when read (gunicorn's `atoms_wrapper_class`).

    It reads like gunicorn's `SafeAtoms`: `{header}i`, `{header}o` and `{variable}e` are looked
    up case-insensitively, a missing atom reads `-`, and `"` is escaped. Each value goes through
    `redact_secret_paths` first and is escaped after, so a redacted segment cannot swallow the
    backslash of an escaped quote.

    It is a read-only mapping, not a `dict`: gunicorn passes it as the log record's `args`, and a
    `dict` would hand its raw values to `items()`, `values()` or a copy (a structured formatter,
    a handler). Here every way of reading goes through `__getitem__`, so every value read is
    redacted, and only the values read are (CORE.34).
    """

    def __init__(self, atoms: Mapping[str, Any]) -> None:
        self.__raw = dict(atoms)

    def __getitem__(self, key: str) -> Any:
        if key.startswith("{"):
            key = key.lower()
        value = self.__raw.get(key, "-")
        if isinstance(value, str):
            return redact_secret_paths(value).replace('"', '\\"')
        return value

    def __contains__(self, key: object) -> bool:
        if isinstance(key, str) and key.startswith("{"):
            key = key.lower()
        return key in self.__raw

    def __iter__(self) -> Iterator[str]:
        return iter(self.__raw)

    def __len__(self) -> int:
        return len(self.__raw)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({dict(self)!r})"


class RedactingLogger(Logger):  # type: ignore[misc]  # gunicorn ships no type information
    atoms_wrapper_class = RedactedAtoms
