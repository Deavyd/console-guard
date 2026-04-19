"""
Project language and framework auto-detection for console-guard.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ProjectContext:
    language: str
    framework: str | None = None
    package_manager: str = "generic"
    version: str | None = None
    dev_command: str | None = None


NODE_FRAMEWORKS = {
    "next": "nextjs",
    "vite": "vite",
    "express": "express",
    "@nestjs/core": "nestjs",
    "@remix-run/dev": "remix",
    "nuxt": "nuxt",
    "@sveltejs/kit": "sveltekit",
    "gatsby": "gatsby",
    "astro": "astro",
}

PYTHON_FRAMEWORKS = {
    "django": "django",
    "fastapi": "fastapi",
    "flask": "flask",
}


def detect_project(path: str = ".") -> ProjectContext:
    root = Path(path).resolve()

    if (root / "package.json").exists():
        return _detect_node(root)
    if _has_any(root, "requirements.txt", "pyproject.toml", "setup.py"):
        return _detect_python(root)
    if (root / "go.mod").exists():
        return ProjectContext(language="go", package_manager="go")
    if (root / "Cargo.toml").exists():
        return ProjectContext(language="rust", package_manager="cargo")
    if (root / "Gemfile").exists():
        return ProjectContext(language="ruby", package_manager="bundler")
    if (root / "composer.json").exists():
        return ProjectContext(language="php", package_manager="composer")
    if _has_any(root, "pom.xml", "build.gradle", "build.gradle.kts"):
        return ProjectContext(language="java", package_manager="gradle" if (root / "build.gradle").exists() or (root / "build.gradle.kts").exists() else "maven")

    return ProjectContext(language="generic")


def _detect_node(root: Path) -> ProjectContext:
    package_json = _read_json(root / "package.json")
    deps = _combined_dependencies(package_json)
    framework = _detect_dependency_match(deps, NODE_FRAMEWORKS)
    package_manager = _detect_node_package_manager(root)
    version = _read_text(root / ".nvmrc") or _extract_package_engine(package_json, "node")
    dev_command = _detect_node_dev_command(package_json)

    return ProjectContext(
        language="node",
        framework=framework,
        package_manager=package_manager,
        version=_clean_version(version),
        dev_command=dev_command,
    )


def _detect_python(root: Path) -> ProjectContext:
    version = _read_text(root / ".python-version")
    framework = None
    pyproject_raw = _read_text(root / "pyproject.toml")

    requirements = _read_text(root / "requirements.txt")
    if requirements:
        framework = _detect_python_requirements_framework(requirements)

    if pyproject_raw and not framework:
        framework = _detect_python_pyproject_framework(pyproject_raw)
    if pyproject_raw and not version:
        version = _extract_python_requires_version(pyproject_raw)

    package_manager = "pip"
    if (root / "poetry.lock").exists() or _is_poetry_project(pyproject_raw):
        package_manager = "poetry"
    elif (root / "uv.lock").exists():
        package_manager = "uv"
    elif (root / "Pipfile").exists():
        package_manager = "pipenv"

    return ProjectContext(
        language="python",
        framework=framework,
        package_manager=package_manager,
        version=_clean_version(version),
        dev_command=None,
    )


def _has_any(root: Path, *names: str) -> bool:
    return any((root / name).exists() for name in names)


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def _read_text(path: Path) -> str | None:
    if not path.exists():
        return None
    try:
        return path.read_text().strip() or None
    except OSError:
        return None


def _combined_dependencies(package_json: dict) -> set[str]:
    deps: set[str] = set()
    for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        raw = package_json.get(key, {})
        if isinstance(raw, dict):
            deps.update(raw.keys())
    return deps


def _detect_dependency_match(deps: set[str], mapping: dict[str, str]) -> str | None:
    for dependency, framework in mapping.items():
        if dependency in deps:
            return framework
    return None


def _detect_node_package_manager(root: Path) -> str:
    if (root / "pnpm-lock.yaml").exists():
        return "pnpm"
    if (root / "yarn.lock").exists():
        return "yarn"
    if (root / "package-lock.json").exists():
        return "npm"
    return "npm"


def _extract_package_engine(package_json: dict, key: str) -> str | None:
    engines = package_json.get("engines", {})
    if isinstance(engines, dict):
        value = engines.get(key)
        if isinstance(value, str):
            return value
    return None


def _detect_node_dev_command(package_json: dict) -> str | None:
    scripts = package_json.get("scripts", {})
    if not isinstance(scripts, dict):
        return None

    for key in ("dev", "start"):
        value = scripts.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _detect_python_requirements_framework(raw: str) -> str | None:
    lower = raw.lower()
    for package, framework in PYTHON_FRAMEWORKS.items():
        if re.search(rf"(^|\n)\s*{re.escape(package)}([<>=!~\[]|$)", lower):
            return framework
    return None


def _detect_python_pyproject_framework(raw: str) -> str | None:
    lower = raw.lower()
    for package, framework in PYTHON_FRAMEWORKS.items():
        if re.search(rf'["\']{re.escape(package)}["\']', lower):
            return framework
        if re.search(rf"\b{re.escape(package)}\b", lower):
            return framework
    return None


def _extract_python_requires_version(raw: str) -> str | None:
    matches = (
        re.search(r'requires-python\s*=\s*["\']([^"\']+)["\']', raw, re.IGNORECASE),
        re.search(r'python\s*=\s*["\']([^"\']+)["\']', raw, re.IGNORECASE),
    )
    for match in matches:
        if match:
            return match.group(1)
    return None


def _clean_version(version: str | None) -> str | None:
    if not version:
        return None
    return version.strip()


def _is_poetry_project(raw: str | None) -> bool:
    if not raw:
        return False
    return "[tool.poetry]" in raw.lower()
