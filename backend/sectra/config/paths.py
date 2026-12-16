"""Where bundled assets live: inside the installed package (wheel) or, in a source
checkout, the repository's top-level ``assets/`` folder."""

from pathlib import Path

_PACKAGE = Path(__file__).resolve().parent.parent


def assets_dir() -> Path:
    packaged = _PACKAGE / "assets"
    if packaged.is_dir():
        return packaged
    return _PACKAGE.parent.parent / "assets"
