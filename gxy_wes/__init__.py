"""A tiny standalone client and CLI for Galaxy's GA4GH WES API.

Designed to be run with ``uvx`` for examples and documentation, e.g.::

    uvx gxy-wes service-info --galaxy-url http://localhost:8080
"""

__version__ = "0.2.0.dev0"

PROJECT_NAME = "gxy-wes"
PROJECT_OWNER = "galaxyproject"

from .client import (  # noqa: E402
    detect_workflow_type,
    WesClient,
    WesError,
)

__all__ = (
    "WesClient",
    "WesError",
    "detect_workflow_type",
    "__version__",
)
