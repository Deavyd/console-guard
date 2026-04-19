# console-guard

[![PyPI](https://img.shields.io/pypi/v/console-guard.svg)](https://pypi.org/project/console-guard/)
[![Python](https://img.shields.io/pypi/pyversions/console-guard.svg)](https://pypi.org/project/console-guard/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Real-time terminal error capture, grouping, and display for local development.

`console-guard` wraps a command or reads a pipe, detects common failure patterns from Python, Node.js, Rust, HTTP responses, and system errors, then groups duplicates into a cleaner live view.

![console-guard demo](https://via.placeholder.com/1200x700.png?text=console-guard+demo+GIF)

## Install

Install with `pip`:

```bash
pip install console-guard
```

Run without a permanent install using `pipx`:

```bash
pipx run console-guard run "npm run dev"
```

## Usage

### `run`

Wrap a command and capture both `stdout` and `stderr`.

```bash
console-guard run "npm run dev" --ui split
console-guard run "node server.js" --ui dashboard
console-guard run "python app.py" --ui stream
```

### `pipe`

Read from stdin when another terminal process already owns execution.

```bash
npm run dev 2>&1 | console-guard pipe --ui split
node server.js 2>&1 | console-guard pipe --ui dashboard
python app.py 2>&1 | console-guard pipe --ui stream
```

### `last`

Open the latest saved session summary.

```bash
console-guard last
```

## Smart detection

At startup, `console-guard` scans the current directory and auto-detects the runtime, framework, package manager, and version when it can. The detected context is shown in the terminal header so the session starts with the right project signal immediately.

```text
✦ Node.js · Next.js · pnpm  │  next dev
```

| Detected | How |
| --- | --- |
| Node.js | `package.json` |
| Python | `requirements.txt`, `pyproject.toml`, or `setup.py` |
| Go | `go.mod` |
| Rust | `Cargo.toml` |
| Ruby | `Gemfile` |
| PHP | `composer.json` |
| Java / Kotlin | `pom.xml`, `build.gradle`, or `build.gradle.kts` |
| Next.js | `next` in `package.json` dependencies |
| Vite | `vite` in `package.json` dependencies |
| Express | `express` in `package.json` dependencies |
| NestJS | `@nestjs/core` in `package.json` dependencies |
| Remix | `@remix-run/dev` in `package.json` dependencies |
| Nuxt | `nuxt` in `package.json` dependencies |
| SvelteKit | `@sveltejs/kit` in `package.json` dependencies |
| Django | `django` in `requirements.txt` or `pyproject.toml` |
| FastAPI | `fastapi` in `requirements.txt` or `pyproject.toml` |
| Flask | `flask` in `requirements.txt` or `pyproject.toml` |
| Package manager | `pnpm-lock.yaml`, `yarn.lock`, `package-lock.json`, `poetry.lock`, `Pipfile`, `uv.lock` |
| Version | `.nvmrc`, `.python-version`, `engines` in `package.json`, or `requires-python` in `pyproject.toml` |
| Dev command | `scripts.dev` or `scripts.start` in `package.json` |

If nothing is detected, `console-guard` falls back to `generic` mode and runs without the extra project banner.

## UI Modes

| Mode | Best for | Behavior |
| --- | --- | --- |
| `split` | Active debugging | Live logs on top, grouped issues below |
| `dashboard` | Monitoring noisy output | Auto-refreshing error table with counts |
| `stream` | Lightweight passthrough | Colorized stream plus grouped summary |

## How It Works

`console-guard` reads terminal output line by line, applies pattern-based error detection, normalizes repeated failures, and increments a count when the same issue appears again. Each run is also saved to `~/.console-guard/latest.json`, so the last session can be reviewed without rerunning the command.

## Features

- Detects common errors from Python, Node.js, Rust, HTTP `4xx` and `5xx`, and socket issues such as `ECONNREFUSED`
- Groups duplicate failures so repeated noise becomes `xN` instead of a wall of identical logs
- Offers three Rich-based terminal interfaces for different workflows
- Works as a wrapper command or as a pipe target
- Stores the latest session locally for quick inspection

## Roadmap

- [x] `run`, `pipe`, and `last` command modes
- [x] Session persistence to `~/.console-guard/latest.json`
- [x] Rich UIs: `split`, `dashboard`, `stream`
- [ ] Publish package to PyPI
- [ ] Add automated release workflow
- [ ] Add tests for detector grouping and CLI behavior
- [ ] Optional desktop notifications for new errors
- [ ] Optional JSON export / structured event stream

## Publish

Build locally:

```bash
python -m build
```

Upload manually:

```bash
python -m twine upload dist/*
```

Or publish automatically with the GitHub Actions workflow in [`.github/workflows/publish.yml`](/home/deavyd/Escritorio/console-guard/.github/workflows/publish.yml:1).

## License

MIT
