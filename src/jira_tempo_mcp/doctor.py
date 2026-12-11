"""Local environment diagnostics — ``jira-tempo-mcp doctor``.

Read-only checks (no network, no writes): runtime, SDK compatibility,
credentials (fingerprints only — values are NEVER printed), foreign
installations, legacy contours. Ends with a verdict line; exit code is
``0`` when there are no PROBLEM findings (WARN is allowed), ``1`` when at
least one PROBLEM was reported.

Credential divergence mode: when a variable is present both in the process
environment AND in a dotenv file with different values, the environment
wins (``load_dotenv(override=False)`` keeps pre-set env values) — a stale
env PAT silently shadows a fresh file. Doctor flags that as PROBLEM and
advises ``unset JIRA_PAT JIRA_BASE_URL JIRA_USER`` (the real-world incident
this guards against).

All scanning logic is factored into pure functions with injected inputs
(:func:`scan_credentials`, :func:`scan_foreign_installs`,
:func:`sdk_finding`, :func:`legacy_findings`, ...) so the test suite drives
every mode on tmp fixtures; :func:`gather` wires them to the live
environment.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import sys
import sysconfig
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib import metadata as importlib_metadata
from importlib.metadata import PackageNotFoundError
from pathlib import Path
from site import getusersitepackages
from urllib.parse import urlsplit, urlunsplit

from dotenv import dotenv_values

from . import VERSION_UNKNOWN
from .config import _ENV_PATH, _REQUIRED_ENV_VARS

#: Supported ``mcp`` SDK range — SINGLE SOURCE OF TRUTH for the doctor.
#: Guarded against ``pyproject.toml`` by
#: ``tests/test_doctor.py::test_sdk_range_constant_matches_pyproject``: if
#: the pin and this constant ever drift apart, CI goes red.
MCP_SUPPORTED_RANGE = ">=2.0,<3"

#: Package name as known to importlib.metadata.
PACKAGE_NAME = "jira-tempo-mcp"

# Severities (ordered lowest -> highest).
OK = "OK"
INFO = "INFO"
WARN = "WARN"
PROBLEM = "PROBLEM"

_SEVERITY_ORDER = {OK: 0, INFO: 1, WARN: 2, PROBLEM: 3}

#: Credential keys the doctor reports on (names + descriptions reused from
#: ``config.py`` so the remediation wording stays in one place).
CREDENTIAL_KEYS: tuple[str, ...] = tuple(name for name, _desc in _REQUIRED_ENV_VARS)


@dataclass
class Finding:
    """One diagnostic finding: severity + human-readable lines."""

    severity: str
    lines: list[str]


@dataclass
class CredStatus:
    """Where one credential key was found (values kept out of rendering)."""

    key: str
    env_value: str | None
    file_value: str | None
    file_path: Path | None


@dataclass
class ForeignInstall:
    """A jira-tempo-mcp installation outside the supported runtime."""

    kind: str
    path: Path
    removal: str


def _version_tuple(raw: str) -> tuple[int, ...]:
    """``'2.3.0rc1'`` -> ``(2, 3, 0)`` — numeric dotted prefix of a version.

    Each dot-separated chunk contributes only its leading digits: a
    non-digit tail on the last chunk (``rc1``, ``post1``, ``dev5``, ``a``/``b``
    pre-release markers) is dropped, so ``2.3.0rc1`` compares equal to
    ``2.3.0`` instead of gaining a phantom ``1`` component.
    """
    parts: list[int] = []
    for chunk in raw.split("+")[0].split("."):
        match = re.match(r"^(\d+)", chunk)
        if match is None:
            break
        parts.append(int(match.group(1)))
    return tuple(parts)


def _padded(a: tuple[int, ...], b: tuple[int, ...]) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Zero-pad both tuples to the same length so ``2`` == ``2.0``."""
    width = max(len(a), len(b))
    return a + (0,) * (width - len(a)), b + (0,) * (width - len(b))


def _version_in_range(version: str, spec: str) -> bool:
    """Evaluate ``version`` against a comma-separated specifier (``>=2.0,<3``).

    Minimal hand-rolled evaluator: the project does not depend on
    ``packaging`` and the doctor must not need it either.
    """
    vt = _version_tuple(version)
    for constraint in spec.split(","):
        match = re.match(r"^(>=|<=|==|!=|>|<)?\s*(.+)$", constraint.strip())
        if match is None:
            continue
        op = match.group(1) or "=="
        bound = _version_tuple(match.group(2))
        left, right = _padded(vt, bound)
        if op == ">=" and not left >= right:
            return False
        if op == "<=" and not left <= right:
            return False
        if op == ">" and not left > right:
            return False
        if op == "<" and not left < right:
            return False
        if op == "==" and left != right:
            return False
        if op == "!=" and left == right:
            return False
    return True


def _fingerprint(value: str) -> str:
    """Safe fingerprint of a credential — never the value itself.

    ``len`` + ``last4`` for normal-length values; short values (<= 8 chars)
    get ``len`` ONLY — for those, last4 is a substantial fraction of the
    secret and would make brute-force trivial.
    """
    if len(value) <= 8:
        return f"len={len(value)}"
    return f"len={len(value)} last4={value[-4:]}"


def _mask_userinfo(url: str) -> str:
    """Mask userinfo (password/token) in a URL — ``scheme://user:secret@host``.

    ``direct_url.json`` origins are normally plain ``file://`` paths, but a
    remote origin could embed credentials; they are replaced with ``***``.
    """
    parts = urlsplit(url)
    if "@" not in (parts.netloc or ""):
        return url
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    return urlunsplit(parts._replace(netloc=f"***@{host}"))


# ---------------------------------------------------------------------------
# Runtime section
# ---------------------------------------------------------------------------


def _recognize_install(
    dist_info: Path | None,
    prefix: str,
    home: Path,
    usersite: Path | None,
    install_mode: str,
) -> str:
    """Classify the install location (official / editable repo / user / unknown)."""
    official_root = home / ".local" / "share" / PACKAGE_NAME
    if (Path(prefix).is_relative_to(official_root)) or (
        dist_info is not None and dist_info.is_relative_to(official_root)
    ):
        return "официальная установка инсталлера (dedicated venv)"
    if install_mode.startswith("editable"):
        return "editable repo checkout — легитимна для разработки"
    if dist_info is not None and usersite is not None and dist_info.is_relative_to(usersite):
        return "pip --user установка (user-site)"
    return "неопознанное расположение"


def runtime_finding(
    python_version: tuple[int, ...],
    requires_python: str,
    executable: str,
    in_venv: bool,
    package_version: str,
    dist_info: Path | None,
    install_mode: str,
    install_origin: str | None,
    prefix: str,
    home: Path,
    usersite: Path | None,
) -> Finding:
    """Runtime section: interpreter vs requires-python, install shape/location."""
    lines: list[str] = []
    severity = OK
    match = re.search(r"(\d+)\.(\d+)", requires_python)
    need = (int(match.group(1)), int(match.group(2))) if match else (3, 11)
    have = (python_version[0], python_version[1])
    if have >= need:
        lines.append(
            f"python {'.'.join(str(p) for p in python_version)} "
            f"(requires-python {requires_python}): OK"
        )
    else:
        severity = PROBLEM
        lines.append(
            f"python {'.'.join(str(p) for p in python_version)}: НИЖЕ requires-python "
            f"{requires_python} — обновите интерпретатор"
        )
    lines.append(f"executable: {executable} ({'venv' if in_venv else 'НЕ venv — системный интерпретатор'})")
    lines.append(f"package: {PACKAGE_NAME} {package_version} ({install_mode})")
    if dist_info is not None:
        lines.append(f"dist-info: {dist_info}")
    if install_origin is not None:
        lines.append(f"origin: {install_origin}")
    location = _recognize_install(dist_info, prefix, home, usersite, install_mode)
    lines.append(f"расположение: {location}")
    if location == "неопознанное расположение":
        # WARN — but never downgrade an already-reported PROBLEM (e.g. python
        # below requires-python) to WARN.
        if severity != PROBLEM:
            severity = WARN
        lines.append("поддерживаемый рантайм — dedicated venv из scripts/install.sh")
    return Finding(severity, lines)


# ---------------------------------------------------------------------------
# SDK section
# ---------------------------------------------------------------------------


def sdk_finding(installed_version: str | None) -> Finding:
    """SDK section: installed mcp version vs :data:`MCP_SUPPORTED_RANGE`."""
    if installed_version is None:
        return Finding(
            PROBLEM,
            [
                "mcp SDK: не найден",
                f"установите: pip install 'mcp{MCP_SUPPORTED_RANGE}'",
            ],
        )
    vt = _version_tuple(installed_version)
    major = vt[0] if vt else 0
    if _version_in_range(installed_version, MCP_SUPPORTED_RANGE):
        return Finding(
            OK,
            [f"mcp SDK {installed_version} — в поддерживаемом диапазоне {MCP_SUPPORTED_RANGE}"],
        )
    if major == 1:
        return Finding(
            PROBLEM,
            [
                f"mcp SDK {installed_version}: сломан: старый SDK, "
                "AttributeError list_tools; pip install 'mcp>=2,<3'",
            ],
        )
    return Finding(
        PROBLEM,
        [
            f"mcp SDK {installed_version}: неподдерживаемый мажор "
            f"(поддерживается {MCP_SUPPORTED_RANGE})",
            "снизьте версию: pip install 'mcp>=2,<3'",
        ],
    )


# ---------------------------------------------------------------------------
# Credentials section
# ---------------------------------------------------------------------------


def _first_file_value(key: str, candidate_files: Sequence[Path]) -> tuple[str | None, Path | None]:
    """First non-empty ``key`` value across dotenv candidates (priority order).

    Mirrors ``config._apply_dotenv_files`` semantics: the first file that
    defines the key wins among files (the process env then overrides them).
    Missing files yield empty mappings from ``dotenv_values``.
    """
    for path in candidate_files:
        if not path.is_file():
            continue
        data = dotenv_values(path)
        value = data.get(key)
        if value and value.strip():
            return value, path
    return None, None


def scan_credentials(
    env: Mapping[str, str],
    candidate_files: Sequence[Path],
) -> list[CredStatus]:
    """Locate each credential key in env and dotenv files (values masked later)."""
    statuses: list[CredStatus] = []
    for key in CREDENTIAL_KEYS:
        env_value = env.get(key, "").strip() or None
        file_value, file_path = _first_file_value(key, candidate_files)
        statuses.append(
            CredStatus(
                key=key,
                env_value=env_value,
                file_value=(file_value or "").strip() or None,
                file_path=file_path,
            )
        )
    return statuses


def credential_findings(statuses: Sequence[CredStatus]) -> list[Finding]:
    """Render credential findings — fingerprints only, values never printed."""
    findings: list[Finding] = []
    diverged: list[str] = []
    for status in statuses:
        if status.env_value and status.file_value and status.env_value != status.file_value:
            diverged.append(status.key)
            findings.append(
                Finding(
                    PROBLEM,
                    [
                        f"{status.key}: ДИВЕРГЕНЦИЯ env-vs-file — env перебивает файл "
                        f"(env {_fingerprint(status.env_value)}; файл "
                        f"{_fingerprint(status.file_value)} в {status.file_path})",
                        "stale env-значение побеждает свежий файл (setdefault-логика) — "
                        f"совет: unset {status.key} и/или исправьте MCP_ENV_FILE",
                    ],
                )
            )
        elif status.env_value and status.file_value:
            findings.append(
                Finding(
                    OK,
                    [
                        f"{status.key}: env+file (identical) — {_fingerprint(status.env_value)}",
                    ],
                )
            )
        elif status.env_value:
            findings.append(Finding(OK, [f"{status.key}: env — {_fingerprint(status.env_value)}"]))
        elif status.file_value and status.file_path is not None:
            findings.append(
                Finding(
                    OK,
                    [
                        f"{status.key}: файл {status.file_path} — "
                        f"{_fingerprint(status.file_value)}",
                    ],
                )
            )
        else:
            findings.append(
                Finding(
                    PROBLEM,
                    [
                        f"{status.key}: не найден (ни в env, ни в файлах)",
                        "ждётся в: env / MCP_ENV_FILE / ~/.config/Code/User/.env.local / "
                        ".env репо (см. docs/configuration)",
                    ],
                )
            )
    if diverged:
        findings.append(
            Finding(
                PROBLEM,
                [
                    "дивергенция env-vs-file — режим «stale env перебивает файл»: "
                    f"совет: unset {' '.join(diverged)}; и/или обновите значение в файле "
                    "(MCP_ENV_FILE)",
                ],
            )
        )
    return findings


# ---------------------------------------------------------------------------
# Foreign installations section
# ---------------------------------------------------------------------------


def scan_foreign_installs(
    home: Path,
    path_env: str,
    usersite: Path | None,
    current_site: Path | None,
    current_script: Path | None,
) -> list[ForeignInstall]:
    """Find jira-tempo-mcp installs outside the supported runtime.

    Locations: pipx venv, pip --user site-packages, ``~/.venvs/`` stray venv,
    and duplicate console scripts across PATH. The running installation's own
    script/site are excluded — they are the current, not a foreign, install.

    Twin implementation — keep in sync:
    ``scripts/install.sh`` (foreign-install detection section).
    """
    found: list[ForeignInstall] = []

    pipx_venv = home / ".local" / "pipx" / "venvs" / PACKAGE_NAME
    if pipx_venv.is_dir():
        found.append(
            ForeignInstall(kind="pipx", path=pipx_venv, removal="pipx uninstall jira-tempo-mcp")
        )

    if usersite is not None:
        is_current = current_site is not None and _same_path(usersite, current_site)
        has_package = (usersite / "jira_tempo_mcp").is_dir() or bool(
            list(usersite.glob("jira_tempo_mcp-*.dist-info"))
        )
        if has_package and not is_current:
            found.append(
                ForeignInstall(
                    kind="pip --user (user-site)",
                    path=usersite,
                    removal="python3 -m pip uninstall jira-tempo-mcp",
                )
            )

    stray_venv = home / ".venvs" / PACKAGE_NAME
    if stray_venv.is_dir():
        found.append(
            ForeignInstall(
                kind="сторонний venv",
                path=stray_venv,
                # shlex.quote: paths with spaces (or shell metacharacters)
                # must not turn a removal advice into a different command.
                removal=f"rm -rf {shlex.quote(str(stray_venv))}",
            )
        )

    seen_dirs: set[str] = set()
    for entry in path_env.split(os.pathsep):
        entry = entry.strip()
        if not entry or entry in seen_dirs or not Path(entry).is_dir():
            continue
        seen_dirs.add(entry)
        script = shutil.which(PACKAGE_NAME, path=entry)
        if script is None:
            continue
        resolved = Path(script).resolve()
        if current_script is not None and _same_path(resolved, current_script):
            continue
        venv_root = resolved.parent.parent
        if (venv_root / "pyvenv.cfg").is_file():
            removal = f"rm -rf {shlex.quote(str(venv_root))} (venv-корень этого скрипта)"
        else:
            removal = f"rm -f {shlex.quote(str(resolved))}"
        found.append(ForeignInstall(kind="дубликат в PATH", path=resolved, removal=removal))

    return found


def _same_path(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return a == b


def foreign_finding(installs: Sequence[ForeignInstall]) -> Finding:
    """Render the foreign-installations section (or an OK line when clean)."""
    if not installs:
        return Finding(OK, ["чужих установок не найдено"])
    lines = ["чужие установки (зоопарк) — поддерживаемый рантайм один:"]
    for install in installs:
        lines.append(f"  • {install.kind}: {install.path}")
        lines.append(f"    удаление: {install.removal}")
    lines.append("dedicated venv из scripts/install.sh — единственный поддерживаемый рантайм")
    return Finding(PROBLEM, lines)


# ---------------------------------------------------------------------------
# Legacy contours section
# ---------------------------------------------------------------------------


def legacy_findings(home: Path) -> list[Finding]:
    """Legacy VS Code ``mcp.json`` mention + distrobox dual-HOME note (read-only)."""
    findings: list[Finding] = []
    mcp_json = home / ".config" / "Code" / "User" / "mcp.json"
    if mcp_json.is_file():
        try:
            text = mcp_json.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        if "jira-tempo" in text.lower():
            findings.append(
                Finding(
                    INFO,
                    [
                        f"легаси-локация: {mcp_json} упоминает jira-tempo; "
                        "целевой контур: ~/.copilot/mcp-config.json + плагинный носитель "
                        "(doctor только читает — продукт туда не пишет)",
                    ],
                )
            )
    if ".distrobox" in home.parts:
        findings.append(
            Finding(
                INFO,
                [
                    "дистробокс-окружение: установки вне $HOME для лаунчеров невидимы (dual-HOME)"
                ],
            )
        )
    if not findings:
        findings.append(Finding(OK, ["легаси-контуров не найдено"]))
    return findings


# ---------------------------------------------------------------------------
# Live environment wiring + verdict
# ---------------------------------------------------------------------------


def _origin_from_direct_url(raw: str) -> tuple[str, str | None]:
    """(install_mode, masked_origin) parsed from a ``direct_url.json`` payload.

    This is a diagnostic boundary reading an EXTERNAL pip metadata file —
    any garbage is possible. After three recurrences of the same crash seed
    (wave 2: ``ValueError`` on a bad port; wave 3: non-dict root; re-pass:
    non-dict nested ``dir_info``) the whole crash class is closed
    CONSTRUCTIVELY: every failure degrades to a no-origin wheel reading —
    the doctor never crashes on metadata and never prints an unmasked URL.
    The isinstance checks are explicit fast-paths for readability; the
    ``except Exception`` is the guarantee, not the guards.
    """
    try:
        data = json.loads(raw)
        # Fast-path (readability): root and nested dir_info must be dicts.
        if not isinstance(data, dict):
            return "wheel (local)", None
        dir_info = data.get("dir_info", {})
        if not isinstance(dir_info, dict):
            return "wheel (local)", None
        editable = bool(dir_info.get("editable", False))
        mode = "editable repo checkout" if editable else "wheel (local)"
        origin = _mask_userinfo(str(data.get("url") or "")) or None
        return mode, origin
    except Exception:
        # Boundary guarantee: any pip-metadata garbage degrades, never crashes.
        return "wheel (local)", None


def _package_info() -> tuple[str, Path | None, str, str | None]:
    """(version, dist_info, install_mode, origin) of the running installation."""
    try:
        dist = importlib_metadata.distribution(PACKAGE_NAME)
    except PackageNotFoundError:
        return VERSION_UNKNOWN, None, "не установлена через pip", None
    ver = dist.version
    dist_info: Path | None = None
    located = dist.locate_file(f"{PACKAGE_NAME.replace('-', '_')}-{ver}.dist-info")
    if Path(str(located)).is_dir():
        dist_info = Path(str(located))
    mode = "wheel"
    origin: str | None = None
    raw_direct_url = dist.read_text("direct_url.json")
    if raw_direct_url:
        mode, origin = _origin_from_direct_url(raw_direct_url)
    return ver, dist_info, mode, origin


def gather(env: Mapping[str, str]) -> list[tuple[str, list[Finding]]]:
    """Run every check against the live environment, grouped by section.

    ``env`` is the pre-import environment snapshot taken by ``cli.py`` —
    reading the live ``os.environ`` here would see dotenv values merged in
    by ``config``'s import-time ``_apply_dotenv_files()`` (P2-1).
    """
    from importlib.metadata import version as _md_version

    try:
        mcp_version: str | None = _md_version("mcp")
    except PackageNotFoundError:
        mcp_version = None

    ver, dist_info, mode, origin = _package_info()
    try:
        dist = importlib_metadata.distribution(PACKAGE_NAME)
        requires_python: str = dist.metadata["Requires-Python"] or ">=3.11"
    except PackageNotFoundError:
        requires_python = ">=3.11"

    # Snapshot-derived roots (the env-vs-env trap works for paths too):
    # dotenv merging at config-import time can change os.environ, so HOME
    # and MCP_ENV_FILE come from the caller's pre-import snapshot, not from
    # the live environment. Path.home() only when the snapshot has no HOME
    # (pathological, but never crash).
    home_value = env.get("HOME", "").strip()
    home = Path(home_value) if home_value else Path.home()
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    # Accepted residual (CC 2026-12-11, wave 3): getusersitepackages() reads
    # the LIVE PYTHONUSERBASE/HOME (post-import-config). A full snapshot would
    # mean reimplementing site.py's platform logic — drift risk outweighs the
    # pathological band (a dotenv with PYTHONUSERBASE); the effect is one
    # detection branch degrading, never a leak or a crash.
    usersite = Path(getusersitepackages())
    current_site = Path(sysconfig.get_paths()["purelib"])
    current_script = Path(sys.executable).parent / PACKAGE_NAME
    candidates: list[Path] = []
    mcp_env_file = env.get("MCP_ENV_FILE", "").strip()
    if mcp_env_file:
        candidates.append(Path(mcp_env_file))
    # Mirror of config._env_local_candidates() standard locations, resolved
    # from the snapshot (that helper reads the live os.getenv — unusable
    # here); the repo .env keeps the lowest priority.
    candidates.extend(
        [
            home / ".config" / "Code" / "User" / ".env.local",
            home / "Library" / "Application Support" / "Code" / "User" / ".env.local",
            home / "AppData" / "Roaming" / "Code" / "User" / ".env.local",
        ]
    )
    candidate_files = [*candidates, _ENV_PATH]

    sections: list[tuple[str, list[Finding]]] = [
        (
            "Runtime",
            [
                runtime_finding(
                    python_version=tuple(sys.version_info[:3]),
                    requires_python=requires_python,
                    executable=sys.executable,
                    in_venv=in_venv,
                    package_version=ver,
                    dist_info=dist_info,
                    install_mode=mode,
                    install_origin=origin,
                    prefix=sys.prefix,
                    home=home,
                    usersite=usersite,
                )
            ],
        ),
        ("SDK", [sdk_finding(mcp_version)]),
        ("Креды", credential_findings(scan_credentials(env, candidate_files))),
        (
            "Чужие установки",
            [
                foreign_finding(
                    scan_foreign_installs(
                        home=home,
                        path_env=env.get("PATH", ""),
                        usersite=usersite,
                        current_site=current_site,
                        current_script=current_script,
                    )
                )
            ],
        ),
        ("Легаси-контуры", legacy_findings(home)),
    ]
    return sections


def verdict(sections: Sequence[tuple[str, Sequence[Finding]]]) -> tuple[str, int]:
    """Worst severity across findings + PROBLEM count -> (verdict, problems).

    An unknown severity string ranks as WARN (not OK): a typo or a future
    severity added upstream must never silently degrade to a clean verdict.
    """
    all_severities = [
        f.severity for _, findings in sections for f in findings
    ]
    problems = sum(1 for s in all_severities if s == PROBLEM)
    worst = OK
    for severity in all_severities:
        rank = _SEVERITY_ORDER.get(severity, _SEVERITY_ORDER[WARN])
        # .get for `worst` too: once an unknown severity has become the
        # provisional worst, a plain lookup would KeyError on the next item.
        if rank > _SEVERITY_ORDER.get(worst, _SEVERITY_ORDER[WARN]):
            worst = severity
    if worst not in _SEVERITY_ORDER:
        worst = WARN
    return worst, problems


def render(sections: Sequence[tuple[str, Sequence[Finding]]]) -> list[str]:
    """Human-readable plain-text report (last line is the verdict)."""
    out = [f"jira-tempo-mcp doctor — диагностика локальной установки (SDK {MCP_SUPPORTED_RANGE})", ""]
    for title, findings in sections:
        out.append(f"== {title} ==")
        for finding in findings:
            out.extend(finding.lines)
        out.append("")
    worst, problems = verdict(sections)
    infos = sum(
        1 for _, findings in sections for f in findings if f.severity == INFO
    )
    if worst == PROBLEM:
        out.append(f"Вердикт: PROBLEM (проблем: {problems})")
    elif worst == WARN:
        out.append("Вердикт: WARN (проблем: 0)")
    elif infos > 0:
        # INFO-only runs stay a clean exit-0 verdict, but the notes must show.
        out.append(f"Вердикт: OK (замечаний INFO: {infos})")
    else:
        out.append("Вердикт: OK")
    return out


def run_doctor(argv: Sequence[str], env: Mapping[str, str]) -> int:
    """CLI entry: print the report, return 0 (no PROBLEM) or 1 (any PROBLEM).

    ``env`` must be the CALLER's pre-import environment snapshot (see
    ``cli.py``): importing :mod:`jira_tempo_mcp.config` runs
    ``_apply_dotenv_files()`` which merges dotenv-file values into
    ``os.environ`` — reading the live ``os.environ`` afterwards would make
    file-only credentials look like env sources.
    """
    if argv:
        print(
            f"jira-tempo-mcp doctor: error: unknown argument(s): {' '.join(argv)}",
            file=sys.stderr,
        )
        return 2
    sections = gather(env=env)
    for line in render(sections):
        print(line)
    _, problems = verdict(sections)
    return 1 if problems else 0
