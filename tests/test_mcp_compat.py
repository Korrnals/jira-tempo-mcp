"""Drift guard for the ``mcp`` SDK API surface ``server.py`` relies on.

The server is built on the mcp 2.x low-level constructor API: handlers are
passed to the ``Server`` constructor via the ``on_list_tools`` /
``on_call_tool`` keyword arguments and return protocol result types
(``ListToolsResult`` / ``CallToolResult``). The mcp 1.x decorators
(``@server.list_tools()`` / ``@server.call_tool()``) were removed in 2.x,
and a future mcp 3.x may remove the constructor surface server.py relies on.
The dependency is pinned ``mcp>=2.0,<3`` in ``pyproject.toml``; these tests
fail loudly if the resolved SDK drifts out of that range or the constructor
surface disappears within it.
"""

from __future__ import annotations

import inspect
from importlib.metadata import version


def test_mcp_pinned_to_major_2() -> None:
    """The installed SDK must resolve to mcp 2.x (constructor API era)."""
    assert int(version("mcp").split(".")[0]) == 2


def test_server_constructor_accepts_handler_kwargs() -> None:
    """``Server.__init__`` must take handlers via ``on_list_tools`` / ``on_call_tool``."""
    from mcp.server import Server

    params = inspect.signature(Server.__init__).parameters
    for name in ("on_list_tools", "on_call_tool"):
        assert name in params, f"Server.__init__ lost the {name} kwarg"
        assert params[name].kind is inspect.Parameter.KEYWORD_ONLY, name


def test_server_module_imports_on_pinned_mcp() -> None:
    """``jira_tempo_mcp.server`` imports cleanly against the installed mcp 2.x."""
    import jira_tempo_mcp.server  # noqa: F401 — import is the assertion


def test_server_constructs_without_run_loop() -> None:
    """Building the jira-tempo-mcp server must not need an event loop / run-loop."""
    from jira_tempo_mcp.config import Config
    from jira_tempo_mcp.server import _build_server

    config = Config(
        jira_base_url="https://jira.example.invalid",
        jira_user="drift-guard",
        jira_pat="synthetic-placeholder-not-a-secret",
    )
    server = _build_server(config)
    assert server is not None
