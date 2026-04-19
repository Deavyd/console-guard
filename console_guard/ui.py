"""
Rich-powered UI components for console-guard.

Three display modes:
  1. dashboard  – live auto-refreshing table of grouped errors
  2. stream     – coloured log lines + summary at the end
  3. split      – panel: raw logs (top) + grouped errors (bottom)
"""

from __future__ import annotations

import threading
from datetime import datetime
from typing import TYPE_CHECKING

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.style import Style
from rich.table import Table
from rich.text import Text
from rich import box

if TYPE_CHECKING:
    from .detector import ErrorDetector, ErrorGroup
    from .detector_lang import ProjectContext

console = Console()

# ── Palette ──────────────────────────────────────────────────────────────────

C_ERROR   = "bold red"
C_WARN    = "bold yellow"
C_OK      = "bold green"
C_DIM     = "dim white"
C_ACCENT  = "bold cyan"
C_TITLE   = "bold white"
C_BORDER  = "bright_black"


# ── Shared helpers ────────────────────────────────────────────────────────────

def _project_text(project: "ProjectContext") -> Text:
    t = Text()
    t.append(" ✦ ", style="bold magenta")
    t.append(_format_project_name(project.language), style="bold cyan")

    if project.framework:
        t.append(" · ", style=C_DIM)
        t.append(_format_project_name(project.framework), style="bold green")

    if project.package_manager and project.package_manager != "generic":
        t.append(" · ", style=C_DIM)
        t.append(project.package_manager, style="bold yellow")

    if project.version:
        t.append(" · ", style=C_DIM)
        t.append(project.version, style=C_DIM)

    if project.dev_command:
        t.append(" · ", style=C_DIM)
        t.append(project.dev_command, style="bold white")

    return t


def _header_text(mode: str, project: "ProjectContext | None" = None) -> Text:
    now = datetime.now().strftime("%H:%M:%S")
    t = Text()
    t.append("  console-guard ", style="bold white on dark_red")
    t.append(f" {mode} ", style="bold black on yellow")
    if project and project.language != "generic":
        t.append(" ", style=C_DIM)
        t.append_text(_project_text(project))
        t.append(" ", style=C_DIM)
        t.append(now, style=C_DIM)
    else:
        t.append(f"  started {now} ", style=C_DIM)
    return t


def _format_project_name(name: str) -> str:
    aliases = {
        "node": "Node.js",
        "nextjs": "Next.js",
        "nestjs": "NestJS",
        "sveltekit": "SvelteKit",
        "fastapi": "FastAPI",
        "java": "Java/Kotlin",
    }
    return aliases.get(name.lower(), name.title())


def _truncate(text: str, width: int = 72) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def _error_table(detector: "ErrorDetector", title: str = "Captured Errors") -> Table:
    tbl = Table(
        title=title,
        box=box.ROUNDED,
        border_style=C_BORDER,
        header_style="bold cyan",
        show_lines=True,
        expand=True,
    )
    tbl.add_column("#", style="dim", width=4, justify="right")
    tbl.add_column("Level", width=8)
    tbl.add_column("Error / Warning", ratio=3)
    tbl.add_column("Count", width=6, justify="right")
    tbl.add_column("Last seen", width=10)
    tbl.add_column("Source", width=8)

    all_groups = sorted(
        detector.groups.values(),
        key=lambda g: g.last_seen,
        reverse=True,
    )

    for i, grp in enumerate(all_groups, 1):
        level_text = (
            Text("ERROR", style=C_ERROR)
            if grp.level == "error"
            else Text("WARN", style=C_WARN)
        )
        count_style = C_ERROR if grp.count > 1 else "white"
        tbl.add_row(
            str(i),
            level_text,
            Text(_truncate(grp.first_line), style="white"),
            Text(str(grp.count), style=count_style),
            Text(grp.last_seen_str, style=C_DIM),
            Text(grp.source, style=C_DIM),
        )

    if not all_groups:
        tbl.add_row("–", Text("–", style=C_DIM), Text("No errors detected yet", style=C_DIM), "–", "–", "–")

    return tbl


def _stats_panel(detector: "ErrorDetector") -> Panel:
    errors   = len(detector.errors)
    warnings = len(detector.warnings)
    lines    = detector.total_lines

    t = Text()
    t.append(f" {errors} ", style="bold white on red" if errors else C_DIM)
    t.append(" errors   ", style=C_DIM)
    t.append(f" {warnings} ", style="bold black on yellow" if warnings else C_DIM)
    t.append(" warnings   ", style=C_DIM)
    t.append(f"{lines} lines processed", style=C_DIM)

    return Panel(t, border_style=C_BORDER, padding=(0, 1))


# ── Mode 1 – Live dashboard ───────────────────────────────────────────────────

class DashboardUI:
    """Auto-refreshing table. Call `start()` → feed lines → `stop()`."""

    def __init__(self, detector: "ErrorDetector", refresh_rate: float = 0.5, project: "ProjectContext | None" = None):
        self._det = detector
        self._rate = refresh_rate
        self._project = project
        self._live: Live | None = None

    def _build(self) -> Layout:
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=1),
            Layout(name="stats",  size=3),
            Layout(name="table"),
        )
        layout["header"].update(_header_text("dashboard", self._project))
        layout["stats"].update(_stats_panel(self._det))
        layout["table"].update(_error_table(self._det))
        return layout

    def start(self):
        self._live = Live(
            self._build(),
            refresh_per_second=1 / self._rate,
            screen=False,
            console=console,
        )
        self._live.start()

    def refresh(self):
        if self._live:
            self._live.update(self._build())

    def stop(self):
        if self._live:
            self._live.stop()
        self._print_summary()

    def _print_summary(self):
        console.print()
        console.rule("[bold red]Session ended[/bold red]")
        console.print(_error_table(self._det, title="Final Error Summary"))
        console.print(_stats_panel(self._det))


# ── Mode 2 – Streaming coloured logs + summary ────────────────────────────────

class StreamUI:
    """Print every raw line with colour-coding; summary at end."""

    def __init__(self, detector: "ErrorDetector", project: "ProjectContext | None" = None):
        self._det = detector
        self._project = project

    def start(self):
        if self._project and self._project.language != "generic":
            console.print(_project_text(self._project))
        console.print(_header_text("stream"))
        console.print()

    def print_line(self, line: str, source: str = "stderr"):
        stripped = line.rstrip("\n")
        if not stripped:
            return

        lower = stripped.lower()
        if any(k in lower for k in ("error", "exception", "traceback", "fatal", "critical", "panic")):
            style = C_ERROR
        elif any(k in lower for k in ("warn", "deprecat")):
            style = C_WARN
        elif any(k in lower for k in ("ok", "success", "ready", "listening", "started", "compiled")):
            style = C_OK
        elif stripped.startswith("  ") or stripped.startswith("\t"):  # stack frame
            style = "red dim"
        else:
            style = C_DIM

        ts = datetime.now().strftime("%H:%M:%S")
        src_badge = Text(f"[{source[:3].upper()}]", style="dim cyan")
        console.print(Text(f"{ts} ", style=C_DIM), src_badge, Text(" " + stripped, style=style), sep="")

    def stop(self):
        console.print()
        console.rule("[bold cyan]Summary[/bold cyan]")
        console.print(_error_table(self._det))
        console.print(_stats_panel(self._det))


# ── Mode 3 – Split panel (logs top, errors bottom) ────────────────────────────

class SplitUI:
    """
    Two-panel live view:
      - top:    last N raw log lines (scrolling buffer)
      - bottom: grouped error table
    """

    LOG_BUFFER_SIZE = 12

    def __init__(self, detector: "ErrorDetector", refresh_rate: float = 0.5, project: "ProjectContext | None" = None):
        self._det   = detector
        self._rate  = refresh_rate
        self._project = project
        self._lines: list[Text] = []
        self._lock  = threading.Lock()
        self._live: Live | None = None

    def _log_panel(self) -> Panel:
        with self._lock:
            lines = list(self._lines[-self.LOG_BUFFER_SIZE :])

        content = Text()
        for t in lines:
            content.append_text(t)
            content.append("\n")

        return Panel(
            content,
            title="[bold white]Live output[/bold white]",
            border_style=C_BORDER,
            padding=(0, 1),
        )

    def _build(self) -> Layout:
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=1),
            Layout(name="logs",   ratio=2),
            Layout(name="errors", ratio=3),
            Layout(name="stats",  size=3),
        )
        layout["header"].update(_header_text("split", self._project))
        layout["logs"].update(self._log_panel())
        layout["errors"].update(_error_table(self._det))
        layout["stats"].update(_stats_panel(self._det))
        return layout

    def start(self):
        self._live = Live(
            self._build(),
            refresh_per_second=1 / self._rate,
            screen=False,
            console=console,
        )
        self._live.start()

    def add_line(self, line: str, source: str = "stderr"):
        stripped = line.rstrip("\n")
        if not stripped:
            return

        lower = stripped.lower()
        if any(k in lower for k in ("error", "exception", "traceback", "fatal")):
            style = Style(color="red")
        elif any(k in lower for k in ("warn", "deprecat")):
            style = Style(color="yellow")
        elif any(k in lower for k in ("ok", "success", "ready", "listening")):
            style = Style(color="green")
        else:
            style = Style(color="white", dim=True)

        ts = datetime.now().strftime("%H:%M:%S")
        t  = Text(f"{ts} [{source[:3].upper()}] {_truncate(stripped, 80)}", style=style)

        with self._lock:
            self._lines.append(t)
            if len(self._lines) > self.LOG_BUFFER_SIZE * 3:
                self._lines = self._lines[-self.LOG_BUFFER_SIZE:]

        if self._live:
            self._live.update(self._build())

    def stop(self):
        if self._live:
            self._live.stop()
        console.print()
        console.rule("[bold cyan]Final Summary[/bold cyan]")
        console.print(_error_table(self._det))
        console.print(_stats_panel(self._det))
