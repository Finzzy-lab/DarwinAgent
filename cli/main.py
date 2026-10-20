"""Compatibility entry point; the CLI presentation lives in :mod:`cli.ui`."""

from .ui import main

__all__ = ["main"]


if __name__ == "__main__":
    raise SystemExit(main())
