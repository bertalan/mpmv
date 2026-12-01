"""Gunicorn logger that redacts action link tokens from the access log (CORE.15).

The web role runs gunicorn with `--logger-class mpmv.gunicorn_logging.RedactingLogger`
(deploy/container/entrypoint.sh). Every access log atom the line reads (request line, path,
referer, a header) goes through `redact_secret_paths`, so an emailed link that a mail scanner
prefetches never writes its live token to stdout.

The redaction is lazy (CORE.34): gunicorn builds an atom for every request header and environ
variable, but the access log format reads only a few. Redacting them all cost an anonymous
request with 100 hostile headers half a second of CPU; now only the atoms read are redacted.
"""

from typing import Any

from gunicorn.glogging import Logger, SafeAtoms

from mpmv.log_redaction import redact_secret_paths


class RedactedAtoms(SafeAtoms):  # type: ignore[misc]  # gunicorn ships no type information
    """gunicorn's `SafeAtoms` (case-insensitive `{header}i` lookups, `-` for a missing atom, `"`
    escaped), redacting each atom when the format reads it.

    The raw atoms are kept: the redaction runs first and the quote escaping after it, so a
    redacted segment cannot swallow the backslash of an escaped quote.
    """

    def __init__(self, atoms: dict[str, Any]) -> None:
        dict.__init__(self, atoms)  # SafeAtoms would escape every atom up front

    def __getitem__(self, key: str) -> Any:
        value = super().__getitem__(key)
        if isinstance(value, str):
            return redact_secret_paths(value).replace('"', '\\"')
        return value


class RedactingLogger(Logger):  # type: ignore[misc]  # gunicorn ships no type information
    atoms_wrapper_class = RedactedAtoms
