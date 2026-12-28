# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Reglas puras de dominio para inferencia de repositorio GitHub, permisos y validación."""

from __future__ import annotations

import re
from pathlib import PurePosixPath, PureWindowsPath

_GITHUB_URL_RE = re.compile(
    r"^(?:https?://(?:[^@/]+@)?github\.com/|ssh://git@github\.com/|git@github\.com:)"
    r"(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$",
    re.IGNORECASE,
)
_SLUG_RE = re.compile(r"^(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$")

PERMISSION_PRESETS: dict[str, dict[str, str]] = {
    "read": {"contents": "read"},
    "write": {"contents": "write"},
    "pr": {"contents": "write", "pull_requests": "write"},
}

_GIT_READ_SUBCOMMANDS = frozenset({"pull", "fetch", "clone", "ls-remote", "archive"})
_GIT_WRITE_SUBCOMMANDS = frozenset({"push"})
_GIT_REMOTE_SUBCOMMANDS = _GIT_READ_SUBCOMMANDS | _GIT_WRITE_SUBCOMMANDS | frozenset({"submodule"})
_GIT_FLAGS_WITH_VALUE = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"})
_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$")

_GH_PR_WRITE_ACTIONS = frozenset({"create", "merge", "edit", "close", "reopen", "ready", "comment", "review"})
_GH_PR_READ_ACTIONS = frozenset({"list", "view", "status", "diff", "checks"})
_GH_ISSUE_WRITE_ACTIONS = frozenset({"create", "edit", "close", "reopen", "comment"})
_GH_ISSUE_READ_ACTIONS = frozenset({"list", "view", "status"})
_GH_RELEASE_WRITE_ACTIONS = frozenset({"create", "upload", "delete", "edit"})

_FORBIDDEN_SHIP_SUFFIXES = (".db", ".sqlite", ".sqlite3", ".log", ".pem", ".key")
_FORBIDDEN_SHIP_DIRS = frozenset({"runtime", "binarios", "datos", "compilaciones"})


def _binary_stem(cmd_head: str) -> str:
    if "\\" in cmd_head:
        return PureWindowsPath(cmd_head).stem.lower()
    return PurePosixPath(cmd_head).stem.lower()


def parse_github_repo_slug(raw: str | None) -> tuple[str, str] | None:
    """Extrae `(owner, repo)` desde una URL de GitHub o un slug `owner/repo`."""
    if not raw:
        return None
    text = raw.strip()
    match = _GITHUB_URL_RE.match(text) or _SLUG_RE.match(text)
    if not match:
        return None
    owner = match.group("owner").strip()
    repo = match.group("repo").strip()
    if not owner or not repo:
        return None
    return owner, repo


def resolve_permission_preset(preset: str | None) -> dict[str, str]:
    """Devuelve el diccionario de permisos asociado a un preset (`read`, `write`, `pr`)."""
    if not preset:
        return {}
    key = preset.strip().lower()
    return dict(PERMISSION_PRESETS.get(key, {}))


def extract_git_workdir(command: list[str]) -> str | None:
    """Extrae el directorio de `-C <dir>` si está presente en un comando `git`."""
    if not command or _binary_stem(command[0]) != "git":
        return None
    args = command[1:]
    idx = 0
    while idx < len(args):
        arg = args[idx]
        if arg == "-C" and idx + 1 < len(args):
            return args[idx + 1]
        if arg.startswith("-C") and len(arg) > 2:
            return arg[2:]
        if arg in _GIT_FLAGS_WITH_VALUE:
            idx += 2
            continue
        if not arg.startswith("-"):
            break
        idx += 1
    return None


def _git_subcommand_and_rest(args: list[str]) -> tuple[str, list[str]]:
    idx = 0
    while idx < len(args):
        arg = args[idx]
        if arg in _GIT_FLAGS_WITH_VALUE:
            idx += 2
            continue
        if any(arg.startswith(f"{flag}=") for flag in _GIT_FLAGS_WITH_VALUE if flag.startswith("--")):
            idx += 1
            continue
        if arg.startswith("-C") and len(arg) > 2:
            idx += 1
            continue
        if arg.startswith("-"):
            idx += 1
            continue
        return arg.lower(), args[idx + 1 :]
    return "", []


def infer_repo_from_command(command: list[str]) -> tuple[str, str] | None:
    """Intenta inferir `(owner, repo)` directamente de los argumentos de `git clone` o `gh --repo`."""
    if not command:
        return None
    binary = _binary_stem(command[0])
    args = command[1:]
    if binary == "git":
        sub, rest = _git_subcommand_and_rest(args)
        if sub == "clone":
            for item in rest:
                if item.startswith("-"):
                    continue
                parsed = parse_github_repo_slug(item)
                if parsed:
                    return parsed
        return None
    if binary == "gh":
        idx = 0
        while idx < len(args):
            arg = args[idx]
            if arg in ("-R", "--repo") and idx + 1 < len(args):
                return parse_github_repo_slug(args[idx + 1])
            if arg.startswith("--repo="):
                return parse_github_repo_slug(arg.split("=", 1)[1])
            if arg.startswith("-R") and len(arg) > 2:
                return parse_github_repo_slug(arg[2:])
            idx += 1
    return None


def requires_github_token(command: list[str]) -> bool:
    """Indica si `command` necesita credenciales de GitHub para ejecutarse."""
    if not command:
        return False
    binary = _binary_stem(command[0])
    if binary == "git":
        sub, _ = _git_subcommand_and_rest(command[1:])
        if not sub:
            return False
        return sub in _GIT_REMOTE_SUBCOMMANDS
    return True


def infer_owner_from_command(command: list[str]) -> str | None:
    """Infiere el propietario/organización de GitHub desde comandos `gh` a nivel de cuenta."""
    parsed_repo = infer_repo_from_command(command)
    if parsed_repo is not None:
        return parsed_repo[0]
    if not command or _binary_stem(command[0]) != "gh":
        return None
    pos = [a for a in command[1:] if not a.startswith("-")]
    if len(pos) >= 3 and pos[0].lower() == "repo" and pos[1].lower() == "list":
        candidate = pos[2].strip()
        if _OWNER_RE.match(candidate):
            return candidate
    return None


def infer_permissions_from_command(command: list[str]) -> dict[str, str]:
    """Infiere los permisos mínimos de GitHub App necesarios para ejecutar `command`."""
    if not command:
        return {"contents": "read"}
    binary = _binary_stem(command[0])
    args = command[1:]
    if binary == "git":
        sub, _ = _git_subcommand_and_rest(args)
        if sub in _GIT_WRITE_SUBCOMMANDS:
            return {"contents": "write"}
        if sub in _GIT_READ_SUBCOMMANDS:
            return {"contents": "read"}
        return {"contents": "read"}

    if binary == "gh":
        pos = [a.lower() for a in args if not a.startswith("-")]
        scope = pos[0] if len(pos) > 0 else ""
        action = pos[1] if len(pos) > 1 else ""
        if scope == "pr":
            if action in _GH_PR_WRITE_ACTIONS:
                return {"contents": "write", "pull_requests": "write"}
            if action in _GH_PR_READ_ACTIONS:
                return {"contents": "read", "pull_requests": "read"}
            return {"contents": "read", "pull_requests": "read"}
        if scope == "issue":
            if action in _GH_ISSUE_WRITE_ACTIONS:
                return {"issues": "write"}
            if action in _GH_ISSUE_READ_ACTIONS:
                return {"issues": "read"}
            return {"issues": "read"}
        if scope == "release":
            if action in _GH_RELEASE_WRITE_ACTIONS:
                return {"contents": "write"}
            return {"contents": "read"}
        if scope in ("workflow", "run"):
            if action in ("run", "enable", "disable", "rerun", "cancel"):
                return {"actions": "write"}
            return {"actions": "read"}
        if scope == "repo" and action in ("create", "edit", "fork", "delete", "rename", "archive"):
            return {"contents": "write"}
        return {"contents": "read"}

    return {"contents": "read"}


def find_forbidden_git_status_files(porcelain_output: str, staged_only: bool = False) -> list[str]:
    """Detecta archivos locales o sensibles (.db, .log, .env*, .pem, .key, datos/) en `git status --porcelain`."""
    flagged: list[str] = []
    for raw_line in (porcelain_output or "").splitlines():
        if len(raw_line) < 4:
            continue
        status_code = raw_line[:2]
        if status_code == "!!":
            continue
        if staged_only and status_code[0] in (" ", "?"):
            continue
        path_part = raw_line[3:].strip()
        if " -> " in path_part:
            path_part = path_part.split(" -> ", 1)[1].strip()
        path_part = path_part.strip('"').replace("\\", "/")
        if not path_part:
            continue
        lower = path_part.lower()
        basename = lower.rsplit("/", 1)[-1]
        parts = [p for p in lower.split("/") if p]
        if (
            lower.endswith(_FORBIDDEN_SHIP_SUFFIXES)
            or basename.startswith(".env")
            or any(seg in _FORBIDDEN_SHIP_DIRS for seg in parts[:-1])
            or (parts and parts[0] in _FORBIDDEN_SHIP_DIRS)
        ):
            flagged.append(path_part)
    return sorted(set(flagged))
