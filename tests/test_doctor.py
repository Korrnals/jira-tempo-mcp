"""Unit tests for ``jira-tempo-mcp doctor`` (every diagnostic mode).

All fixtures are synthetic (tmp_path / fake env dicts / fake PAT values) —
doctor's scanning functions take injected inputs, so nothing here touches the
real environment or prints real credential values.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from jira_tempo_mcp.doctor import (
    MCP_SUPPORTED_RANGE,
    OK,
    PROBLEM,
    _version_in_range,
    credential_findings,
    foreign_finding,
    legacy_findings,
    runtime_finding,
    scan_credentials,
    scan_foreign_installs,
    sdk_finding,
    verdict,
)


def _sections_verdict(
    sections: list[tuple[str, list[Any]]],
) -> tuple[str, int]:
    return verdict(sections)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Guard: MCP_SUPPORTED_RANGE must not drift from pyproject.toml
# ---------------------------------------------------------------------------


def test_sdk_range_constant_matches_pyproject() -> None:
    """Single source of truth: the doctor constant == the pyproject mcp pin."""
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    mcp_deps = [d for d in data["project"]["dependencies"] if d.startswith("mcp")]
    assert len(mcp_deps) == 1, f"expected exactly one mcp dependency, got {mcp_deps}"
    specifier = mcp_deps[0].removeprefix("mcp")
    assert specifier == MCP_SUPPORTED_RANGE


# ---------------------------------------------------------------------------
# SDK section
# ---------------------------------------------------------------------------


def test_sdk_in_range_is_ok() -> None:
    for version in ("2.0.0", "2.3.0", "2.10.1"):
        finding = sdk_finding(version)
        assert finding.severity == OK, version


def test_sdk_1x_is_problem_with_migration_advice() -> None:
    finding = sdk_finding("1.30.0")
    assert finding.severity == PROBLEM
    text = "\n".join(finding.lines)
    assert "AttributeError list_tools" in text
    assert "pip install 'mcp>=2,<3'" in text


def test_sdk_3x_is_problem_with_unsupported_major() -> None:
    finding = sdk_finding("3.5.1")
    assert finding.severity == PROBLEM
    assert "неподдерживаемый мажор" in "\n".join(finding.lines)


def test_sdk_missing_is_problem() -> None:
    assert sdk_finding(None).severity == PROBLEM


def test_version_in_range_padding_and_bounds() -> None:
    assert _version_in_range("2", ">=2.0,<3")
    assert _version_in_range("2.0", ">=2.0,<3")
    assert not _version_in_range("1.99", ">=2.0,<3")
    assert not _version_in_range("3.0", ">=2.0,<3")


# ---------------------------------------------------------------------------
# Credentials section
# ---------------------------------------------------------------------------


def _write_env_file(path: Path, values: dict[str, str]) -> Path:
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    return path


def test_credentials_env_file_divergence_detected(tmp_path: Path) -> None:
    """Env PAT vs file PAT mismatch -> PROBLEM + unset advice, values never printed."""
    env_pat = "synthetic-env-pat-1234"
    file_pat = "synthetic-file-pat-5678"
    env_file = _write_env_file(tmp_path / ".env.local", {"JIRA_PAT": file_pat})

    statuses = scan_credentials(
        env={"JIRA_PAT": env_pat},
        candidate_files=[env_file],
    )
    findings = credential_findings(statuses)
    problems = [f for f in findings if f.severity == PROBLEM]
    assert problems, "divergence must be flagged"
    text = "\n".join(line for f in findings for line in f.lines)
    assert "ДИВЕРГЕНЦИЯ env-vs-file" in text
    assert "unset JIRA_PAT" in text
    assert f"len={len(env_pat)}" in text
    # The whole point: values must never appear, only fingerprints.
    assert env_pat not in text
    assert file_pat not in text


def test_credentials_matching_env_and_file_ok(tmp_path: Path) -> None:
    pat = "synthetic-matching-pat"
    values = {
        "JIRA_PAT": pat,
        "JIRA_BASE_URL": "https://jira.example.invalid",
        "JIRA_USER": "doctor",
    }
    env_file = _write_env_file(tmp_path / ".env.local", values)
    statuses = scan_credentials(dict(values), [env_file])
    findings = credential_findings(statuses)
    assert all(f.severity == OK for f in findings)
    assert "env+file (identical)" in "\n".join(line for f in findings for line in f.lines)


def test_credentials_missing_reported_as_problem(tmp_path: Path) -> None:
    empty_file = tmp_path / ".env.local"
    empty_file.write_text("OTHER_VAR=1\n", encoding="utf-8")
    statuses = scan_credentials(env={}, candidate_files=[empty_file])
    findings = credential_findings(statuses)
    assert len(findings) >= 3
    assert all(f.severity == PROBLEM for f in findings)
    text = "\n".join(line for f in findings for line in f.lines)
    assert "MCP_ENV_FILE" in text  # verdict tells where credentials are expected


# ---------------------------------------------------------------------------
# Foreign installations section
# ---------------------------------------------------------------------------


def test_foreign_installs_listed_with_removal_commands(tmp_path: Path) -> None:
    home = tmp_path / "home"
    pipx = home / ".local" / "pipx" / "venvs" / "jira-tempo-mcp"
    pipx.mkdir(parents=True)
    usersite = tmp_path / "usersite"
    (usersite / "jira_tempo_mcp").mkdir(parents=True)
    stray = home / ".venvs" / "jira-tempo-mcp"
    stray.mkdir(parents=True)
    bindir = tmp_path / "some-bin"
    bindir.mkdir()
    script = bindir / "jira-tempo-mcp"
    script.write_text("#!/bin/sh\n", encoding="utf-8")
    script.chmod(0o755)

    installs = scan_foreign_installs(
        home=home,
        path_env=f"{bindir}",
        usersite=usersite,
        current_site=None,
        current_script=None,
    )
    kinds = {i.kind for i in installs}
    assert "pipx" in kinds
    assert "pip --user (user-site)" in kinds
    assert "сторонний venv" in kinds
    assert "дубликат в PATH" in kinds
    removals = "\n".join(i.removal for i in installs)
    assert "pipx uninstall jira-tempo-mcp" in removals
    assert "python3 -m pip uninstall jira-tempo-mcp" in removals

    finding = foreign_finding(installs)
    assert finding.severity == PROBLEM
    assert "единственный поддерживаемый рантайм" in "\n".join(finding.lines)


def test_foreign_current_install_not_reported(tmp_path: Path) -> None:
    bindir = tmp_path / "current-venv-bin"
    bindir.mkdir()
    script = bindir / "jira-tempo-mcp"
    script.write_text("#!/bin/sh\n", encoding="utf-8")
    script.chmod(0o755)
    installs = scan_foreign_installs(
        home=tmp_path / "home",
        path_env=f"{bindir}",
        usersite=None,
        current_site=None,
        current_script=script,
    )
    assert installs == []


def test_foreign_venv_root_removal_for_path_script(tmp_path: Path) -> None:
    """A PATH script whose grandparent holds pyvenv.cfg -> remove the venv root."""
    venv_root = tmp_path / "faux-venv"
    bindir = venv_root / "bin"
    bindir.mkdir(parents=True)
    script = bindir / "jira-tempo-mcp"
    script.write_text("#!/bin/sh\n", encoding="utf-8")
    script.chmod(0o755)
    (venv_root / "pyvenv.cfg").write_text("home = /x\n", encoding="utf-8")

    installs = scan_foreign_installs(
        home=tmp_path / "home",
        path_env=f"{bindir}",
        usersite=None,
        current_site=None,
        current_script=None,
    )
    assert len(installs) == 1
    assert installs[0].removal.startswith("rm -rf")
    assert str(venv_root) in installs[0].removal


# ---------------------------------------------------------------------------
# Legacy contours section
# ---------------------------------------------------------------------------


def test_legacy_mcp_json_mention_is_info(tmp_path: Path) -> None:
    mcp_json = tmp_path / ".config" / "Code" / "User" / "mcp.json"
    mcp_json.parent.mkdir(parents=True)
    mcp_json.write_text('{"mcpServers": {"jira-tempo": {"command": "x"}}}', encoding="utf-8")
    findings = legacy_findings(tmp_path)
    assert findings[0].severity == "INFO"
    text = "\n".join(line for f in findings for line in f.lines)
    assert "легаси-локация" in text
    assert ".copilot/mcp-config.json" in text


def test_distrobox_home_note(tmp_path: Path) -> None:
    box_home = tmp_path / ".distrobox" / "ubuntu" / "home"
    box_home.mkdir(parents=True)
    findings = legacy_findings(box_home)
    text = "\n".join(line for f in findings for line in f.lines)
    assert "дистробокс-окружение" in text


def test_clean_legacy_home_is_ok(tmp_path: Path) -> None:
    findings = legacy_findings(tmp_path)
    assert all(f.severity == OK for f in findings)


# ---------------------------------------------------------------------------
# Runtime section + fresh-install verdict
# ---------------------------------------------------------------------------


def test_runtime_python_below_requires_is_problem() -> None:
    finding = runtime_finding(
        python_version=(3, 10, 2),
        requires_python=">=3.11",
        executable="/usr/bin/python3.10",
        in_venv=False,
        package_version="0.8.4",
        dist_info=None,
        install_mode="wheel",
        install_origin=None,
        prefix="/usr",
        home=Path("/nonexistent-home"),
        usersite=None,
    )
    assert finding.severity == PROBLEM


def test_runtime_unrecognized_location_is_warn() -> None:
    finding = runtime_finding(
        python_version=(3, 12, 3),
        requires_python=">=3.11",
        executable="/opt/random/bin/python",
        in_venv=True,
        package_version="0.8.4",
        dist_info=None,
        install_mode="wheel (local)",
        install_origin=None,
        prefix="/opt/random",
        home=Path("/nonexistent-home"),
        usersite=None,
    )
    assert finding.severity == "WARN"


def test_fresh_valid_install_verdict_ok(tmp_path: Path) -> None:
    """Mode (i): fresh valid editable install + in-range SDK + consistent creds."""
    pat = "synthetic-ok-pat"
    env_file = _write_env_file(
        tmp_path / ".env.local",
        {"JIRA_PAT": pat, "JIRA_BASE_URL": "https://jira.example.invalid", "JIRA_USER": "doctor"},
    )
    env = {"JIRA_PAT": pat, "JIRA_BASE_URL": "https://jira.example.invalid", "JIRA_USER": "doctor"}
    sections: list[tuple[str, list[Any]]] = [
        (
            "Runtime",
            [
                runtime_finding(
                    python_version=(3, 12, 3),
                    requires_python=">=3.11",
                    executable="/repo/.venv/bin/python",
                    in_venv=True,
                    package_version="0.8.4",
                    dist_info=None,
                    install_mode="editable repo checkout",
                    install_origin="file:///repo",
                    prefix="/repo/.venv",
                    home=tmp_path / "home",
                    usersite=None,
                )
            ],
        ),
        ("SDK", [sdk_finding("2.3.0")]),
        ("Креды", credential_findings(scan_credentials(env, [env_file]))),
        (
            "Чужие установки",
            [
                foreign_finding(
                    scan_foreign_installs(
                        home=tmp_path / "home",
                        path_env="",
                        usersite=None,
                        current_site=None,
                        current_script=None,
                    )
                )
            ],
        ),
        ("Легаси-контуры", legacy_findings(tmp_path / "home")),
    ]
    severity, problems = _sections_verdict(sections)
    assert severity == OK
    assert problems == 0


def test_problem_verdict_exit_code(tmp_path: Path) -> None:
    """Mode (vi)-adjacent: missing creds flip the verdict -> exit-code contract."""
    sections = [("Креды", credential_findings(scan_credentials({}, [])))]
    severity, problems = _sections_verdict(sections)
    assert severity == PROBLEM
    assert problems > 0
