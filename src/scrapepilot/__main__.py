"""Allow `python -m scrapepilot` as well as the `scrapepilot` console script."""

from .cli import main

if __name__ == "__main__":
    main()
