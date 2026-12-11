"""Unit tests for ``jira-tempo-mcp doctor`` (every diagnostic mode).

All fixtures are synthetic (tmp_path / fake env dicts / fake PAT values) —
doctor's scanning functions take injected inputs, so nothing here touches the
real environment or prints real credential values.
"""

from __future__ import annotations

import shlex
import tomllib
from pathlib import Path

import pytest

import jira_tempo_mcp
from jira_tempo_mcp.doctor import (
    MCP_SUPPORTED_RANGE,
    OK,
    PROBLEM,
    WARN,
    Finding,
    _fingerprint,
    _mask_userinfo,
    _origin_from_direct_url,
    _recognize_install,
    _version_in_range,
    _version_tuple,
    credential_findings,
    foreign_finding,
    gather,
    legacy_findings,
    render,
    run_doctor,
    runtime_finding,
    scan_credentials,
    scan_foreign_installs,
    sdk_finding,
    verdict,
)

CREDENTIAL_VALUES: dict[str, str] = {
    "JIRA_PAT": "synthetic-pat-value",
    "JIRA_BASE_URL": "https://synthetic.example.invalid",
    "JIRA_USER": "synthetic-user",
}


def _verdict(sections: list[tuple[str, list[Finding]]]) -> tuple[str, int]:
    return verdict(sections)


def _joined(findings: list[Finding]) -> str:
    return "\n".join(line for f in findings for line in f.lines)


# ---------------------------------------------------------------------------
# Guards: single sources of truth
# ---------------------------------------------------------------------------


def test_sdk_range_constant_matches_pyproject() -> None:
    """Single source of truth: the doctor constant == the pyproject mcp pin."""
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    mcp_deps = [d for d in data["project"]["dependencies"] if d.startswith("mcp")]
    assert len(mcp_deps) == 1, f"expected exactly one mcp dependency, got {mcp_deps}"
    specifier = mcp_deps[0].removeprefix("mcp")
    assert specifier == MCP_SUPPORTED_RANGE


def test_version_unknown_sentinel_single_source() -> None:
    """doctor must import VERSION_UNKNOWN, never redefine its own sentinel."""
    from jira_tempo_mcp import doctor as doctor_module

    assert doctor_module.VERSION_UNKNOWN is jira_tempo_mcp.VERSION_UNKNOWN  # type: ignore[attr-defined]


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


def test_version_tuple_drops_prerelease_tail() -> None:
    """Non-digit tails (rc/post/dev/a/b) must not become phantom components."""
    assert _version_tuple("2.3.0rc1") == (2, 3, 0)
    assert _version_tuple("2.0.post1") == (2, 0)
    assert _version_tuple("2.3.0dev5") == (2, 3, 0)
    assert _version_tuple("2.0b2") == (2, 0)
    assert _version_tuple("2") == (2,)
    assert _version_tuple("1.30.0+local") == (1, 30, 0)


# ---------------------------------------------------------------------------
# Secrets hardening: fingerprint + URL masking
# ---------------------------------------------------------------------------


def test_fingerprint_short_value_hides_last4() -> None:
    """Short secrets (<= 8 chars) get len only — last4 would expose too much."""
    assert _fingerprint("abc") == "len=3"
    assert _fingerprint("12345678") == "len=8"
    assert "last4" not in _fingerprint("12345678")
    assert _fingerprint("123456789") == "len=9 last4=6789"


def test_mask_userinfo_masks_credentials() -> None:
    masked = _mask_userinfo("https://user:secret-token@example.com/rest/api/2")
    assert "secret-token" not in masked
    assert "***@example.com" in masked
    assert masked.startswith("https://")
    assert _mask_userinfo("https://example.com/no/userinfo") == "https://example.com/no/userinfo"
    assert _mask_userinfo("file:///var/home/repo") == "file:///var/home/repo"


def test_origin_direct_url_malformed_no_crash() -> None:
    """Malformed direct_url (invalid port -> ValueError in urlsplit) must not
    crash and must never fall through with an unmasked origin."""
    mode, origin = _origin_from_direct_url(
        '{"url": "https://user:pass@host:notaport/x", "dir_info": {"editable": false}}'
    )
    assert mode == "wheel (local)"
    assert origin is None
    mode, origin = _origin_from_direct_url(
        '{"url": "file:///repo", "dir_info": {"editable": true}}'
    )
    assert mode == "editable repo checkout"
    assert origin == "file:///repo"
    mode, origin = _origin_from_direct_url("not-json-at-all")
    assert mode == "wheel (local)"
    assert origin is None


@pytest.mark.parametrize(
    "payload",
    ["[1,2]", "42", '"a plain string"', "null", "true"],
)
def test_origin_direct_url_non_dict_payloads_no_crash(payload: str) -> None:
    """MF-1: any unexpected JSON root type must degrade, never crash."""
    mode, origin = _origin_from_direct_url(payload)
    assert mode == "wheel (local)"
    assert origin is None


@pytest.mark.parametrize(
    "payload",
    ['{"dir_info": 42}', '{"dir_info": null}', '{"dir_info": [1]}', '{"dir_info": "x"}'],
)
def test_origin_direct_url_nested_dir_info_garbage(payload: str) -> None:
    """[F]: garbage in the NESTED dir_info must degrade too — the whole
    crash class is boundary-guarded, not enumerated."""
    mode, origin = _origin_from_direct_url(payload)
    assert mode == "wheel (local)"
    assert origin is None


def test_origin_direct_url_valid_payload_still_parses() -> None:
    """Sanity: the boundary guard must not swallow valid payloads."""
    mode, origin = _origin_from_direct_url(
        '{"dir_info": {"editable": true}, "url": "file:///repo"}'
    )
    assert mode == "editable repo checkout"
    assert origin == "file:///repo"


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
    text = _joined(findings)
    assert "ДИВЕРГЕНЦИЯ env-vs-file" in text
    assert "unset JIRA_PAT" in text
    assert f"len={len(env_pat)}" in text
    # The whole point: values must never appear, only fingerprints.
    assert env_pat not in text
    assert file_pat not in text


def test_credentials_matching_env_and_file_ok(tmp_path: Path) -> None:
    values = {
        "JIRA_PAT": "synthetic-matching-pat",
        "JIRA_BASE_URL": "https://jira.example.invalid",
        "JIRA_USER": "doctor",
    }
    env_file = _write_env_file(tmp_path / ".env.local", values)
    statuses = scan_credentials(dict(values), [env_file])
    findings = credential_findings(statuses)
    assert all(f.severity == OK for f in findings)
    text = _joined(findings)
    assert "env+file (identical)" in text
    # Identical is still a secret-bearing branch — values must not leak.
    for value in values.values():
        assert value not in text


def test_credentials_env_only_is_ok(tmp_path: Path) -> None:
    """No dotenv file -> env-only source, OK branch, «env —» wording."""
    statuses = scan_credentials(dict(CREDENTIAL_VALUES), [tmp_path / "missing.env"])
    findings = credential_findings(statuses)
    assert all(f.severity == OK for f in findings)
    text = _joined(findings)
    assert "JIRA_PAT: env — len=" in text
    assert CREDENTIAL_VALUES["JIRA_PAT"] not in text


def test_credentials_file_only_is_ok(tmp_path: Path) -> None:
    """File source with no env override -> OK branch naming the file path."""
    env_file = _write_env_file(tmp_path / ".env.local", dict(CREDENTIAL_VALUES))
    statuses = scan_credentials(env={}, candidate_files=[env_file])
    findings = credential_findings(statuses)
    assert all(f.severity == OK for f in findings)
    text = _joined(findings)
    assert f"файл {env_file} — len=" in text
    assert CREDENTIAL_VALUES["JIRA_PAT"] not in text


def test_credentials_missing_reported_as_problem(tmp_path: Path) -> None:
    empty_file = tmp_path / ".env.local"
    empty_file.write_text("OTHER_VAR=1\n", encoding="utf-8")
    statuses = scan_credentials(env={}, candidate_files=[empty_file])
    findings = credential_findings(statuses)
    assert len(findings) >= 3
    assert all(f.severity == PROBLEM for f in findings)
    text = _joined(findings)
    assert "MCP_ENV_FILE" in text  # verdict tells where credentials are expected


@pytest.mark.parametrize("mode", ["divergence", "file-only", "env-only"])
@pytest.mark.parametrize(
    "key", ["JIRA_PAT", "JIRA_BASE_URL", "JIRA_USER"]
)
def test_no_secret_leak_across_keys_and_modes(
    tmp_path: Path, key: str, mode: str
) -> None:
    """Leak matrix: 3 keys x 3 modes — values never reach the report text."""
    env_values = dict(CREDENTIAL_VALUES)
    file_values = {k: v + "-from-file" for k, v in CREDENTIAL_VALUES.items()}
    env_file = tmp_path / ".env.local"

    if mode == "divergence":
        env = env_values
    elif mode == "file-only":
        env = {k: v for k, v in env_values.items() if k != key}
    else:  # env-only
        env = env_values
        file_values = {k: v for k, v in file_values.items() if k != key}
    _write_env_file(env_file, file_values)

    statuses = scan_credentials(env=env, candidate_files=[env_file])
    findings = credential_findings(statuses)
    target = next(f for f in findings if f.lines and key in f.lines[0])

    if mode == "divergence":
        assert target.severity == PROBLEM, key
    else:
        assert target.severity == OK, key
        word = "файл" if mode == "file-only" else "env —"
        assert word in _joined([target]), (key, mode)

    text = _joined(findings)
    assert CREDENTIAL_VALUES[key] not in text
    if key in file_values:  # env-only drops the key from the file side
        assert file_values[key] not in text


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
    # Removal advice must shell-quote paths (P3-3).
    stray_install = next(i for i in installs if i.kind == "сторонний venv")
    assert stray_install.removal == f"rm -rf {shlex.quote(str(stray))}"

    finding = foreign_finding(installs)
    assert finding.severity == PROBLEM
    assert "единственный поддерживаемый рантайм" in "\n".join(finding.lines)


def test_foreign_quote_handles_path_metacharacters(tmp_path: Path) -> None:
    """P3-D: a space (or any shell metachar) in the path must produce a
    quoted removal advice — a bare rm -rf would target the wrong paths."""
    home = tmp_path / "my home dir"  # metachar in the scanned root itself
    stray = home / ".venvs" / "jira-tempo-mcp"
    stray.mkdir(parents=True)
    installs = scan_foreign_installs(
        home=home,
        path_env="",
        usersite=None,
        current_site=None,
        current_script=None,
    )
    assert len(installs) == 1
    assert " " in str(stray)
    assert installs[0].removal == f"rm -rf '{stray}'"  # shlex.quote form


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
    text = _joined(findings)
    assert "легаси-локация" in text
    assert ".copilot/mcp-config.json" in text


def test_distrobox_home_note(tmp_path: Path) -> None:
    box_home = tmp_path / ".distrobox" / "ubuntu" / "home"
    box_home.mkdir(parents=True)
    findings = legacy_findings(box_home)
    text = _joined(findings)
    assert "дистробокс-окружение" in text


def test_clean_legacy_home_is_ok(tmp_path: Path) -> None:
    findings = legacy_findings(tmp_path)
    assert all(f.severity == OK for f in findings)


# ---------------------------------------------------------------------------
# Runtime section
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


def test_runtime_problem_not_downgraded_by_unknown_location() -> None:
    """Regression: python-below-minimum (PROBLEM) + unrecognized location must
    stay PROBLEM — the location branch once downgraded severity to WARN."""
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
    assert "расположение: неопознанное расположение" in finding.lines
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
    assert finding.severity == WARN


def test_recognize_install_official_root(tmp_path: Path) -> None:
    """The installer's dedicated venv under ~/.local/share/jira-tempo-mcp."""
    official = "официальная установка инсталлера (dedicated venv)"
    prefix = tmp_path / ".local" / "share" / "jira-tempo-mcp" / ".venv"
    assert (
        _recognize_install(None, str(prefix), tmp_path, None, "wheel") == official
    )
    dist_info = prefix / "lib" / "python3.12" / "site-packages" / "jira_tempo_mcp-0.8.4.dist-info"
    assert (
        _recognize_install(dist_info, "/usr", tmp_path, None, "wheel") == official
    )


def test_recognize_install_user_site(tmp_path: Path) -> None:
    """dist-info inside the user site-packages -> pip --user recognition."""
    usersite = tmp_path / ".local" / "lib" / "python3.12" / "site-packages"
    dist_info = usersite / "jira_tempo_mcp-0.8.4.dist-info"
    assert (
        _recognize_install(dist_info, "/usr", tmp_path, usersite, "wheel")
        == "pip --user установка (user-site)"
    )


def test_recognize_install_editable_repo(tmp_path: Path) -> None:
    assert (
        _recognize_install(None, "/repo/.venv", tmp_path, None, "editable repo checkout")
        == "editable repo checkout — легитимна для разработки"
    )


# ---------------------------------------------------------------------------
# Verdict + render + CLI entry
# ---------------------------------------------------------------------------


def test_verdict_unknown_severity_treated_as_warn() -> None:
    """An unknown severity string must never silently count as OK."""
    sections: list[tuple[str, list[Finding]]] = [
        ("SDK", [Finding("WEIRD", ["?"])]),
    ]
    worst, problems = _verdict(sections)
    assert worst == WARN
    assert problems == 0
    assert "Вердикт: WARN" in render(sections)[-1]


def test_verdict_unknown_severity_before_ok_no_keyerror() -> None:
    """Regression: [unknown, OK] once KeyError'd — the comparison looked up
    the provisional worst (already unknown) in _SEVERITY_ORDER."""
    sections: list[tuple[str, list[Finding]]] = [
        # P2-A: the unknown severity is the point of the case.
        ("SDK", [Finding("ERROR", ["?"]), Finding(OK, ["fine"])]),
    ]
    worst, problems = _verdict(sections)
    assert worst == WARN
    assert problems == 0
    assert "Вердикт: WARN" in render(sections)[-1]


def test_render_verdict_formats() -> None:
    """Pin the verdict-line formats (docs example depends on them)."""
    ok_sections: list[tuple[str, list[Finding]]] = [("SDK", [sdk_finding("2.3.0")])]
    lines = render(ok_sections)
    assert lines[0].startswith("jira-tempo-mcp doctor")
    assert "== SDK ==" in lines
    assert lines[-1] == "Вердикт: OK"

    info_sections: list[tuple[str, list[Finding]]] = [
        ("Легаси-контуры", legacy_findings(Path("/nonexistent/.distrobox/x"))),
    ]
    assert render(info_sections)[-1] == "Вердикт: OK (замечаний INFO: 1)"

    warn_sections: list[tuple[str, list[Finding]]] = [
        (
            "Runtime",
            [
                runtime_finding(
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
            ],
        )
    ]
    assert render(warn_sections)[-1] == "Вердикт: WARN (проблем: 0)"

    problem_sections: list[tuple[str, list[Finding]]] = [
        ("SDK", [sdk_finding("1.30.0")]),
        ("Креды", credential_findings(scan_credentials({}, []))),
    ]
    assert render(problem_sections)[-1].startswith("Вердикт: PROBLEM")


def test_run_doctor_unknown_argument_exits_2() -> None:
    assert run_doctor(["--bogus"], env={}) == 2


def test_gather_reads_roots_from_snapshot(tmp_path: Path) -> None:
    """P3-B: HOME and MCP_ENV_FILE must come from the snapshot env —
    dotenv merging (config import-time) must not redirect the scans to the
    live roots."""
    env_file = tmp_path / "snap.env"
    env_file.write_text("JIRA_PAT=snapshot-file-pat-1234\n", encoding="utf-8")
    snap_home = tmp_path / "snap-home"
    snap_home.mkdir()

    env = {
        "HOME": str(snap_home),
        "MCP_ENV_FILE": str(env_file),
        "JIRA_PAT": "snapshot-env-pat-5678",
    }
    sections = gather(env=env)
    text = "\n".join(line for _, fs in sections for f in fs for line in f.lines)
    assert str(env_file) in text, "MCP_ENV_FILE must be honored from the snapshot"
    # This machine's live HOME contains .distrobox; the snapshot one does not,
    # so a distrobox note here would mean the live HOME leaked into the scan.
    assert "дистробокс-окружение" not in text

    # And the mirror: a snapshot HOME inside .distrobox must trip the note
    # even where the live HOME would not.
    box_home = tmp_path / ".distrobox" / "box" / "home"
    box_home.mkdir(parents=True)
    env2 = {"HOME": str(box_home), "JIRA_PAT": "snapshot-env-pat-5678"}
    sections2 = gather(env=env2)
    text2 = "\n".join(line for _, fs in sections2 for f in fs for line in f.lines)
    assert "дистробокс-окружение" in text2


# ---------------------------------------------------------------------------
# Fresh-install verdict (integration over all sections)
# ---------------------------------------------------------------------------


def test_fresh_valid_install_verdict_ok(tmp_path: Path) -> None:
    """Mode (i): fresh valid editable install + in-range SDK + consistent creds."""
    pat = "synthetic-ok-pat"
    env_file = _write_env_file(
        tmp_path / ".env.local",
        {"JIRA_PAT": pat, "JIRA_BASE_URL": "https://jira.example.invalid", "JIRA_USER": "doctor"},
    )
    env = {"JIRA_PAT": pat, "JIRA_BASE_URL": "https://jira.example.invalid", "JIRA_USER": "doctor"}
    sections: list[tuple[str, list[Finding]]] = [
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
    severity, problems = _verdict(sections)
    assert severity == OK
    assert problems == 0


def test_problem_verdict_exit_code(tmp_path: Path) -> None:
    """Mode (vi)-adjacent: missing creds flip the verdict -> exit-code contract."""
    sections: list[tuple[str, list[Finding]]] = [
        ("Креды", credential_findings(scan_credentials({}, [])))
    ]
    severity, problems = _verdict(sections)
    assert severity == PROBLEM
    assert problems > 0
