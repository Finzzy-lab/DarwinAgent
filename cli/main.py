"""Compatibility entry point; the CLI presentation lives in :mod:`ui.cli`."""

from ui.cli import main

__all__ = ["main"]


if __name__ == "__main__":
    raise SystemExit(main())
