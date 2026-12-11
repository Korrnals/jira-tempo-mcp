"""Jira + Tempo MCP server package."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("jira-tempo-mcp")
except PackageNotFoundError:  # pragma: no cover — source tree without a pip install
    __version__ = "0.0.0+unknown"
