"""Personal data masked out of the diagnostics a user pastes into a public issue:
home paths (they give the login name), emails, `login@host` terminal titles."""

from __future__ import annotations

import re
from pathlib import Path

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PATH_END = r"(?![\w.-])"


def email(address: str) -> str:
    """`jane.doe@example.com` -> `j…@e….com`."""
    local, _, domain = address.partition("@")
    head, dot, last = domain.rpartition(".")
    if not dot:
        return f"{local[:1]}…@{domain[:1]}…"
    return f"{local[:1]}…@{head[:1]}….{last}"


def _homes() -> list[str]:
    home = Path.home()
    try:
        resolved = home.resolve()
    except OSError:
        resolved = home
    found = {str(p) for p in (home, resolved) if p.parent != p}
    return sorted(found, key=len, reverse=True)


def text(line: str) -> str:
    homes = _homes()
    for home in homes:
        line = re.sub(re.escape(home) + _PATH_END, "~", line)
    line = _EMAIL.sub(lambda found: email(found.group()), line)
    logins = {Path(home).name for home in homes}
    for login in sorted(logins, key=len, reverse=True):
        line = re.sub(rf"(?<![\w.-]){re.escape(login)}@[\w.-]+", "…@…", line)
    return line
