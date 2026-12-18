"""Application-specific exceptions with user-friendly messages."""


class ScrapePilotError(Exception):
    """Base class for errors that should be shown to the user without a traceback."""


class InvalidInputError(ScrapePilotError):
    """The user supplied an invalid URL, name, option, or other input."""


class BrowserUnavailableError(ScrapePilotError):
    """No usable Chromium-based browser could be started."""


class PageLoadError(ScrapePilotError):
    """A page could not be loaded."""


class RobotsDisallowedError(ScrapePilotError):
    """robots.txt does not allow fetching the requested URL."""


class ScrapeError(ScrapePilotError):
    """The scraping run could not extract data."""


class StorageError(ScrapePilotError):
    """A database or export operation failed."""


class ConnectionNotFoundError(StorageError):
    """A saved database connection does not exist."""


class RecipeNotFoundError(ScrapePilotError):
    """A recipe with the requested name does not exist."""
