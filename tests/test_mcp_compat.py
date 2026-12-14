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
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from mcp.server import Server
from mcp.types import CallToolRequestParams, CallToolResult, ListToolsResult

from jira_tempo_mcp import VERSION_UNKNOWN
from jira_tempo_mcp import __version__ as package_version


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


def _build_drift_guard_server() -> Server[Any]:
    from jira_tempo_mcp.config import Config
    from jira_tempo_mcp.server import _build_server

    return _build_server(
        Config(
            jira_base_url="https://jira.example.invalid",
            jira_user="drift-guard",
            jira_pat="synthetic-placeholder-not-a-secret",
        )
    )


async def test_registered_handlers_return_protocol_results() -> None:
    """Invocation guard: the constructor-registered handlers, called directly.

    Fetches the handlers the way the SDK dispatches them
    (``Server.get_request_handler``) and invokes them with fake ``(ctx,
    params)`` — the result types are the 2.x contract this server relies on.
    """
    from mcp.types import TextContent

    from jira_tempo_mcp.server import TOOLS

    server = _build_drift_guard_server()
    list_entry = server.get_request_handler("tools/list")
    call_entry = server.get_request_handler("tools/call")
    assert list_entry is not None, "tools/list handler not registered"
    assert call_entry is not None, "tools/call handler not registered"

    # tools/list ignores both arguments -> bare None ctx/params are fine.
    listed = await list_entry.handler(None, None)  # type: ignore[arg-type]
    assert isinstance(listed, ListToolsResult)
    assert [t.name for t in listed.tools] == [t.name for t in TOOLS]

    # Existing tool: the handler opens a client and fails fast offline — the
    # error must come back as TEXT CONTENT (error-as-content contract),
    # never as a raised exception or an is_error result.
    existing = await call_entry.handler(
        None,
        CallToolRequestParams(name=TOOLS[0].name, arguments={}),  # type: ignore[arg-type]
    )
    assert isinstance(existing, CallToolResult)
    assert existing.is_error is False
    assert isinstance(existing.content[0], TextContent)
    assert existing.content[0].text != ""  # type: ignore[union-attr]

    # Unknown tool: friendly text content, same contract.
    missing = await call_entry.handler(
        None,
        CallToolRequestParams(name="definitely_not_a_tool", arguments={}),  # type: ignore[arg-type]
    )
    assert isinstance(missing, CallToolResult)
    assert missing.content[0].text.startswith("Unknown tool:")  # type: ignore[union-attr]


async def test_serverinfo_version_tracks_package_metadata() -> None:
    """Regression: stale serverInfo version lived three releases (0.8.1).

    ``__version__`` must come from package metadata so the serverInfo the
    MCP clients see always matches the installed distribution. On a cold
    clone the metadata lookup raises ``PackageNotFoundError`` and the
    package honestly falls back to ``VERSION_UNKNOWN`` — the expected
    server_version tracks exactly that: metadata when installed, the
    package fallback otherwise.
    """
    try:
        expected = version("jira-tempo-mcp")
    except PackageNotFoundError:
        # cold-clone semantics (cluster runner has no editable install):
        # the server reports the package's VERSION_UNKNOWN fallback there.
        expected = VERSION_UNKNOWN
    server = _build_drift_guard_server()
    opts = server.create_initialization_options()
    assert opts.server_name == "jira-tempo-mcp"
    assert opts.server_version == package_version == expected
