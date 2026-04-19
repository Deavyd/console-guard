import json

from console_guard.detector_lang import detect_project


def _write_json(path, payload):
    path.write_text(json.dumps(payload))


def test_detect_node_basic(tmp_path):
    _write_json(tmp_path / "package.json", {"name": "app", "version": "1.0.0"})

    ctx = detect_project(tmp_path)

    assert ctx.language == "node"
    assert ctx.framework is None
    assert ctx.package_manager == "npm"


def test_detect_node_nextjs_framework(tmp_path):
    _write_json(tmp_path / "package.json", {"dependencies": {"next": "^14.0.0"}})

    ctx = detect_project(tmp_path)

    assert ctx.language == "node"
    assert ctx.framework == "nextjs"


def test_detect_node_vite_framework(tmp_path):
    _write_json(tmp_path / "package.json", {"dependencies": {"vite": "^5.0.0"}})

    ctx = detect_project(tmp_path)

    assert ctx.language == "node"
    assert ctx.framework == "vite"


def test_detect_node_package_manager_yarn(tmp_path):
    _write_json(tmp_path / "package.json", {"name": "app"})
    (tmp_path / "yarn.lock").write_text("")

    ctx = detect_project(tmp_path)

    assert ctx.package_manager == "yarn"


def test_detect_node_package_manager_pnpm(tmp_path):
    _write_json(tmp_path / "package.json", {"name": "app"})
    (tmp_path / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'")

    ctx = detect_project(tmp_path)

    assert ctx.package_manager == "pnpm"


def test_detect_node_dev_command(tmp_path):
    _write_json(tmp_path / "package.json", {"scripts": {"dev": "next dev"}})

    ctx = detect_project(tmp_path)

    assert ctx.dev_command == "next dev"


def test_detect_node_version_from_nvmrc(tmp_path):
    _write_json(tmp_path / "package.json", {"name": "app"})
    (tmp_path / ".nvmrc").write_text("18.17.0\n")

    ctx = detect_project(tmp_path)

    assert ctx.version == "18.17.0"


def test_detect_python_basic_from_requirements(tmp_path):
    (tmp_path / "requirements.txt").write_text("requests==2.32.0\n")

    ctx = detect_project(tmp_path)

    assert ctx.language == "python"
    assert ctx.package_manager == "pip"


def test_detect_python_poetry_from_pyproject(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        """
[tool.poetry]
name = "app"
version = "0.1.0"
"""
    )

    ctx = detect_project(tmp_path)

    assert ctx.language == "python"
    assert ctx.package_manager == "poetry"


def test_detect_python_version_from_pyproject(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        """
[project]
name = "app"
requires-python = ">=3.11"
"""
    )

    ctx = detect_project(tmp_path)

    assert ctx.language == "python"
    assert ctx.version == ">=3.11"


def test_detect_python_django_framework(tmp_path):
    (tmp_path / "requirements.txt").write_text("django>=5.0\n")

    ctx = detect_project(tmp_path)

    assert ctx.language == "python"
    assert ctx.framework == "django"


def test_detect_python_fastapi_framework(tmp_path):
    (tmp_path / "requirements.txt").write_text("fastapi==0.115.0\n")

    ctx = detect_project(tmp_path)

    assert ctx.language == "python"
    assert ctx.framework == "fastapi"


def test_detect_go_runtime(tmp_path):
    (tmp_path / "go.mod").write_text("module example.com/app\n")

    ctx = detect_project(tmp_path)

    assert ctx.language == "go"


def test_detect_rust_runtime(tmp_path):
    (tmp_path / "Cargo.toml").write_text("[package]\nname = 'app'\n")

    ctx = detect_project(tmp_path)

    assert ctx.language == "rust"


def test_detect_ruby_runtime(tmp_path):
    (tmp_path / "Gemfile").write_text("source 'https://rubygems.org'\n")

    ctx = detect_project(tmp_path)

    assert ctx.language == "ruby"


def test_detect_node_takes_priority_over_python(tmp_path):
    _write_json(tmp_path / "package.json", {"name": "app"})
    (tmp_path / "requirements.txt").write_text("django\n")

    ctx = detect_project(tmp_path)

    assert ctx.language == "node"


def test_detect_generic_for_empty_directory(tmp_path):
    ctx = detect_project(tmp_path)

    assert ctx.language == "generic"
    assert ctx.framework is None
