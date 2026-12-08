"""Allow `python -m longtail_dd ...`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
