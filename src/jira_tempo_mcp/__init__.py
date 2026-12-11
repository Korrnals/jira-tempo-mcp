"""Jira + Tempo MCP server package."""

from importlib.metadata import PackageNotFoundError, version

#: Non-release fallback when the package is not pip-installed. Single source
#: of truth — `jira_tempo_mcp.doctor` imports this constant instead of
#: redefining it (guarded by tests/test_doctor.py).
VERSION_UNKNOWN = "0.0.0+unknown"

try:
    __version__ = version("jira-tempo-mcp")
except PackageNotFoundError:  # pragma: no cover — source tree without a pip install
    __version__ = VERSION_UNKNOWN
