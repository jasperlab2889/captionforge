"""Allow running CaptionForge as: python -m captionforge ..."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
