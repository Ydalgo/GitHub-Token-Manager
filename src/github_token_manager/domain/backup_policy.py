# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
"""Reglas puras de dominio para respaldo append-only y mínimo privilegio (ADR-0007).

No realiza operaciones de entrada/salida ni importa otras capas del proyecto.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath

OAUTH_FULL_ACCOUNT_WARNING = (
    "AVISO DE SEGURIDAD: La sesión OAuth completa otorga permisos sobre TODA tu cuenta de GitHub "
    "(todos los repositorios). Se recomienda encarecidamente usar una GitHub App acotada por proyecto "
    "('gtm app token --repo <owner/repo> --perm contents=write') para limitar el radio de impacto."
)

BACKUPS_DISABLED_WARNING = (
    "AVISO DE RESPALDO: Has desactivado una o ambas copias de seguridad locales. "
    "Ante un borrado o sustitución accidental podrías no disponer de recuperación completa."
)


@dataclass(frozen=True)
class BackupPolicyConfig:
    """Configuración de retención y habilitación de las dos copias locales."""

    short_enabled: bool = True
    long_enabled: bool = True
    short_ttl_days: int = 7
    long_ttl_days: int = 45
    max_size_mb: int = 1024
    min_free_disk_mb: int = 512


def requires_explicit_confirmation(command: list[str]) -> tuple[bool, str | None]:
    """Indica si el comando es destructivo a nivel de cuenta/remoto y exige confirmación humana."""
    if not command:
        return False, None
    if _binary_stem(command[0]) != "gh":
        return False, None
    return _is_destructive_gh(command[1:])


_ALLOWED_EXEC_BINARIES = frozenset({"git", "gh"})
_PROTECTED_BRANCHES = frozenset({"main", "master"})


def is_allowed_exec_binary(command: list[str]) -> bool:
    """Lista blanca por defecto para evitar exfiltración de tokens vía prompt injection."""
    if not command:
        return False
    return _binary_stem(command[0]) in _ALLOWED_EXEC_BINARIES


def is_protected_branch_force_push(command: list[str]) -> tuple[bool, str | None]:
    """Bloquea reescritura o borrado remoto sobre ramas protegidas (main, master, release/*)."""
    if not command or _binary_stem(command[0]) != "git":
        return False, None
    args = [a.lower() for a in command[1:]]
    if "push" not in args:
        return False, None
    destructive, _ = _is_destructive_git(command[1:])
    if not destructive:
        return False, None

    for item in args:
        if item.startswith("-"):
            continue
        clean = item.lstrip("+:").split(":")[-1].removeprefix("refs/heads/")
        if clean in _PROTECTED_BRANCHES or clean.startswith("release/"):
            return True, f"push destructivo sobre rama protegida '{clean}'"
    return False, None


def _binary_stem(cmd_head: str) -> str:
    if "\\" in cmd_head:
        return PureWindowsPath(cmd_head).stem.lower()
    return PurePosixPath(cmd_head).stem.lower()


def is_destructive_command(command: list[str]) -> tuple[bool, str | None]:
    """Determina si un comando git o gh implica borrado o sustitución total/parcial."""
    if not command:
        return False, None

    binary = _binary_stem(command[0])
    args = command[1:]

    if binary == "git":
        return _is_destructive_git(args)
    if binary == "gh":
        return _is_destructive_gh(args)
    return False, None


def _is_destructive_git(args: list[str]) -> tuple[bool, str | None]:
    # Saltar flags globales de git antes del subcomando (-C <dir>, -c k=v, etc.)
    idx = 0
    while idx < len(args) and args[idx].startswith("-"):
        if args[idx] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
            idx += 2
        else:
            idx += 1
    if idx >= len(args):
        return False, None

    sub = args[idx].lower()
    rest = args[idx + 1 :]
    flags = {a for a in rest if a.startswith("-")}

    if sub == "push":
        force_flags = {"-f", "--force", "--force-with-lease", "--force-if-includes", "--delete", "-d", "--mirror"}
        if flags & force_flags or any(a.startswith("--force-with-lease=") for a in rest):
            return True, "git push con reescritura o borrado remoto"
        for item in rest:
            if not item.startswith("-") and (item.startswith("+") or item.startswith(":")):
                return True, "git push con refspec de sustitución o borrado"
        return False, None

    if sub == "branch":
        if "-D" in flags or "--delete" in flags or "-d" in flags:
            return True, "git branch borrado de rama"
        return False, None

    if sub == "reset" and "--hard" in flags:
        return True, "git reset --hard (sustitución del árbol de trabajo)"

    if sub == "clean":
        if "--force" in flags or any(a.startswith("-") and not a.startswith("--") and "f" in a[1:] for a in rest):
            return True, "git clean forzado (borrado de archivos locales)"
        return False, None

    if sub == "checkout":
        if "-f" in flags or "--force" in flags or "--" in rest:
            return True, "git checkout con posible sustitución de archivos"
        return False, None

    if sub == "restore":
        if "--staged" not in flags or "--worktree" in flags or "." in rest:
            return True, "git restore (sustitución de archivos en disco)"
        return False, None

    if sub == "tag" and ("-d" in flags or "--delete" in flags):
        return True, "git tag borrado de etiqueta"

    return False, None


def _is_destructive_gh(args: list[str]) -> tuple[bool, str | None]:
    tokens = [a.lower() for a in args if not a.startswith("-")]
    if len(tokens) >= 2:
        pair = (tokens[0], tokens[1])
        if pair in {
            ("repo", "delete"),
            ("repo", "archive"),
            ("release", "delete"),
            ("release", "delete-asset"),
            ("gist", "delete"),
            ("secret", "delete"),
            ("variable", "delete"),
        }:
            return True, f"gh {pair[0]} {pair[1]}"
    if tokens and tokens[0] == "api":
        upper_args = [a.upper() for a in args]
        if "DELETE" in upper_args:
            return True, "gh api DELETE"
    return False, None
