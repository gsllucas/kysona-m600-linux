"""Access to bundled data files, working both from a source tree and a zipapp."""

from __future__ import annotations

from importlib import resources as _importlib_resources


def _root():
    return _importlib_resources.files("kysona") / "resources"


def read_text(relative_path: str) -> str:
    return (_root() / relative_path).read_bytes().decode("utf-8-sig", errors="replace")


def read_bytes(relative_path: str) -> bytes:
    return (_root() / relative_path).read_bytes()


def list_directory(relative_path: str) -> list[str]:
    return sorted(entry.name for entry in (_root() / relative_path).iterdir())
