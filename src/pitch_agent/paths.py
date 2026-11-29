"""Path checks shared by the `card` and `eval` commands."""

from __future__ import annotations

import os
from pathlib import Path


def is_inside(path: Path, folder: Path) -> bool:
    """True if ``path`` is ``folder`` or below it, also on a case-insensitive file system or
    through a symlink (compared as files on disk where they exist)."""
    folder = folder.resolve()
    if not folder.exists():
        return path.resolve().is_relative_to(folder)
    resolved = path.resolve()
    return any(candidate == folder or (candidate.exists() and os.path.samefile(candidate, folder))
               for candidate in (resolved, *resolved.parents))
