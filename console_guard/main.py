"""
console-guard CLI
─────────────────
Usage:
  # Wrap a command (run mode)
  console-guard run "npm run dev" --ui dashboard
  console-guard run "python app.py" --ui stream
  console-guard run "node server.js" --ui split

  # Pipe mode  (reads stdin)
  npm run dev 2>&1 | console-guard pipe --ui split
  node server.js 2>&1 | console-guard pipe --ui dashboard

  # Show last saved session
  console-guard last
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

import click
from rich.console import Console
from rich.text import Text

from .detector import ErrorDetector
from .detector_lang import ProjectContext, detect_project
from .ui import DashboardUI, StreamUI, SplitUI

console = Console()

# ── Log persistence ───────────────────────────────────────────────────────────

LOG_DIR = Path.home() / ".console-guard"


def _save_session(detector: ErrorDetector):
    LOG_DIR.mkdir(exist_ok=True)
    ts   = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = LOG_DIR / f"session_{ts}.json"
    data = {
        "timestamp": ts,
        "total_lines": detector.total_lines,
        "errors": [
            {
                "key":         g.key,
                "level":       g.level,
                "first_line":  g.first_line,
                "count":       g.count,
                "last_seen":   g.last_seen_str,
                "source":      g.source,
                "stack_lines": g.stack_lines,
            }
            for g in detector.groups.values()
        ],
    }
    path.write_text(json.dumps(data, indent=2))
    # also keep a symlink / copy as "latest"
    latest = LOG_DIR / "latest.json"
    latest.write_text(json.dumps(data, indent=2))
    console.print(f"\n[dim]Session saved → {path}[/dim]")


# ── UI factory ────────────────────────────────────────────────────────────────

def _make_ui(name: str, detector: ErrorDetector, project: ProjectContext | None = None):
    name = name.lower()
    if name == "dashboard":
        return DashboardUI(detector, project=project)
    elif name == "stream":
        return StreamUI(detector, project=project)
    elif name == "split":
        return SplitUI(detector, project=project)
    else:
        raise click.BadParameter(f"Unknown UI mode: {name}")


# ── Shared processing loop ────────────────────────────────────────────────────

def _process_stream(stream, source: str, detector: ErrorDetector, ui):
    """Read lines from *stream*, feed to detector + ui."""
    for raw_line in stream:
        if isinstance(raw_line, bytes):
            line = raw_line.decode("utf-8", errors="replace")
        else:
            line = raw_line

        detector.feed(line, source=source)

        if isinstance(ui, StreamUI):
            ui.print_line(line, source=source)
        elif isinstance(ui, SplitUI):
            ui.add_line(line, source=source)
        elif isinstance(ui, DashboardUI):
            ui.refresh()


# ── CLI ───────────────────────────────────────────────────────────────────────

@click.group()
def cli():
    """console-guard – capture and group terminal errors in real time."""
    pass


# ─ run ────────────────────────────────────────────────────────────────────────

@cli.command()
@click.argument("command")
@click.option(
    "--ui",
    "ui_mode",
    default="split",
    type=click.Choice(["dashboard", "stream", "split"], case_sensitive=False),
    show_default=True,
    help="Display mode.",
)
@click.option("--save/--no-save", default=True, show_default=True, help="Save session log.")
def run(command: str, ui_mode: str, save: bool):
    """
    Wrap COMMAND and capture its output.

    \b
    Example:
      console-guard run "npm run dev"
      console-guard run "python app.py" --ui dashboard
    """
    project = detect_project()
    detector = ErrorDetector(language_hint=project.language)
    ui       = _make_ui(ui_mode, detector, project=project)

    ui.start()

    proc = subprocess.Popen(
        command,
        shell=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    def handle_sigint(sig, frame):
        proc.terminate()

    signal.signal(signal.SIGINT, handle_sigint)

    # Read stdout and stderr concurrently
    def read_stderr():
        _process_stream(proc.stderr, "stderr", detector, ui)

    t = threading.Thread(target=read_stderr, daemon=True)
    t.start()

    _process_stream(proc.stdout, "stdout", detector, ui)
    t.join()
    proc.wait()

    detector.flush()
    ui.stop()

    if save:
        _save_session(detector)

    sys.exit(proc.returncode)


# ─ pipe ───────────────────────────────────────────────────────────────────────

@cli.command()
@click.option(
    "--ui",
    "ui_mode",
    default="split",
    type=click.Choice(["dashboard", "stream", "split"], case_sensitive=False),
    show_default=True,
    help="Display mode.",
)
@click.option("--save/--no-save", default=True, show_default=True, help="Save session log.")
def pipe(ui_mode: str, save: bool):
    """
    Read from stdin (pipe mode).

    \b
    Example:
      npm run dev 2>&1 | console-guard pipe
      node server.js 2>&1 | console-guard pipe --ui dashboard
    """
    if sys.stdin.isatty():
        console.print("[red]No piped input detected.[/red] Use like: [cyan]your-cmd 2>&1 | console-guard pipe[/cyan]")
        sys.exit(1)

    project = detect_project()
    detector = ErrorDetector(language_hint=project.language)
    ui       = _make_ui(ui_mode, detector, project=project)

    ui.start()

    try:
        _process_stream(sys.stdin, "pipe", detector, ui)
    except KeyboardInterrupt:
        pass

    detector.flush()
    ui.stop()

    if save:
        _save_session(detector)


# ─ last ───────────────────────────────────────────────────────────────────────

@cli.command()
def last():
    """Show the last saved session summary."""
    latest = LOG_DIR / "latest.json"
    if not latest.exists():
        console.print("[yellow]No sessions saved yet.[/yellow]")
        return

    data = json.loads(latest.read_text())
    console.print()
    console.rule(f"[bold cyan]Last session – {data['timestamp']}[/bold cyan]")
    console.print(f"[dim]Lines processed: {data['total_lines']}[/dim]")
    console.print()

    errors   = [e for e in data["errors"] if e["level"] == "error"]
    warnings = [e for e in data["errors"] if e["level"] == "warning"]

    from rich.table import Table
    from rich import box

    tbl = Table(box=box.ROUNDED, border_style="bright_black", expand=True, show_lines=True)
    tbl.add_column("Level",   width=8)
    tbl.add_column("Error",   ratio=4)
    tbl.add_column("Count",   width=6, justify="right")
    tbl.add_column("Last seen", width=10)
    tbl.add_column("Source",  width=8)

    for e in sorted(data["errors"], key=lambda x: x["level"]):
        lvl = Text("ERROR", style="bold red") if e["level"] == "error" else Text("WARN", style="bold yellow")
        tbl.add_row(lvl, e["first_line"][:80], str(e["count"]), e["last_seen"], e["source"])

    console.print(tbl)
    t = Text()
    t.append(f" {len(errors)} ", style="bold white on red" if errors else "dim")
    t.append(" errors   ", style="dim")
    t.append(f" {len(warnings)} ", style="bold black on yellow" if warnings else "dim")
    t.append(" warnings", style="dim")
    console.print(t)
    console.print()


def main():
    cli()


if __name__ == "__main__":
    main()
