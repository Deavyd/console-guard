"""
Error detection and grouping engine for console-guard.
"""

import re
import hashlib
from datetime import datetime
from dataclasses import dataclass, field
from typing import Optional

# ── Patterns ────────────────────────────────────────────────────────────────

ERROR_PATTERNS = [
    # Python
    re.compile(r"(Traceback \(most recent call last\))", re.IGNORECASE),
    re.compile(r"^\s*([\w.]+Error|[\w.]+Exception):", re.MULTILINE),
    # JavaScript / Node
    re.compile(r"(TypeError|ReferenceError|SyntaxError|RangeError|URIError|EvalError):", re.IGNORECASE),
    re.compile(r"(UnhandledPromiseRejection|UnhandledRejection)", re.IGNORECASE),
    re.compile(r"Error:\s.+", re.IGNORECASE),
    re.compile(r"at\s+\S+\s+\(.*:\d+:\d+\)"),          # JS stack frame
    # Generic
    re.compile(r"\b(FATAL|CRITICAL|PANIC)\b", re.IGNORECASE),
    re.compile(r"\bfailed\b.{0,60}", re.IGNORECASE),
    re.compile(r"exit\s+(?:code|status)\s*[1-9]", re.IGNORECASE),
    re.compile(r"ENOENT|EACCES|ECONNREFUSED|ETIMEDOUT", re.IGNORECASE),
    re.compile(r"Error\b", re.IGNORECASE),
    # HTTP errors (4xx/5xx)
    re.compile(r"\b[45]\d{2}\b"),
]

LANGUAGE_PATTERN_PRIORITY = {
    "python": [
        re.compile(r"(Traceback \(most recent call last\))", re.IGNORECASE),
        re.compile(r"^\s*([\w.]+Error|[\w.]+Exception):", re.MULTILINE),
    ],
    "node": [
        re.compile(r"(TypeError|ReferenceError|SyntaxError|RangeError|URIError|EvalError):", re.IGNORECASE),
        re.compile(r"(UnhandledPromiseRejection|UnhandledRejection)", re.IGNORECASE),
        re.compile(r"at\s+\S+\s+\(.*:\d+:\d+\)"),
        re.compile(r"Error:\s.+", re.IGNORECASE),
    ],
    "rust": [
        re.compile(r"\bthread '.*' panicked at\b", re.IGNORECASE),
        re.compile(r"^\s*error(\[[A-Z0-9]+\])?:", re.IGNORECASE),
    ],
    "go": [
        re.compile(r"\bpanic:\b", re.IGNORECASE),
        re.compile(r"^\s*fatal error:\s", re.IGNORECASE),
    ],
}

WARNING_PATTERNS = [
    re.compile(r"\b(warn(?:ing)?|deprecated?|deprecation)\b", re.IGNORECASE),
    re.compile(r"WARN\b"),
]

STACK_FRAME_PATTERNS = [
    re.compile(r"^\s+at\s+", re.MULTILINE),             # JS
    re.compile(r'^\s+File ".*", line \d+', re.MULTILINE),  # Python
    re.compile(r"^\s+from\s+\S+:\d+", re.MULTILINE),    # Rust
]


def _prioritized_error_patterns(language_hint: str | None) -> list[re.Pattern]:
    language = (language_hint or "generic").lower()
    preferred = LANGUAGE_PATTERN_PRIORITY.get(language, [])
    preferred_ids = {id(pattern) for pattern in preferred}
    remaining = [pattern for pattern in ERROR_PATTERNS if id(pattern) not in preferred_ids]
    return [*preferred, *remaining]


def _is_error_line(line: str, language_hint: str | None = None) -> bool:
    return any(pattern.search(line) for pattern in _prioritized_error_patterns(language_hint))


def _is_warning_line(line: str) -> bool:
    return any(p.search(line) for p in WARNING_PATTERNS)


def _is_stack_frame(line: str) -> bool:
    return any(p.search(line) for p in STACK_FRAME_PATTERNS)


# ── Data structures ──────────────────────────────────────────────────────────

@dataclass
class ErrorGroup:
    key: str                       # short hash used as ID
    first_line: str                # headline of the error
    count: int = 1
    occurrences: list[datetime] = field(default_factory=list)
    stack_lines: list[str] = field(default_factory=list)
    source: str = "unknown"        # stderr / stdout / pipe
    level: str = "error"           # error | warning

    @property
    def last_seen(self) -> datetime:
        return self.occurrences[-1] if self.occurrences else datetime.now()

    @property
    def last_seen_str(self) -> str:
        return self.last_seen.strftime("%H:%M:%S")


def _make_key(first_line: str) -> str:
    """Stable 8-char hash for deduplication."""
    cleaned = re.sub(r"\d+", "N", first_line.strip())   # normalise numbers
    return hashlib.md5(cleaned.encode()).hexdigest()[:8]


# ── Detector class ───────────────────────────────────────────────────────────

class ErrorDetector:
    """
    Stateful detector.  Feed lines one at a time via `feed(line, source)`.
    Collects ErrorGroup objects, deduplicating by normalised first line.
    """

    def __init__(self, language_hint: str | None = None):
        self.groups: dict[str, ErrorGroup] = {}
        self.total_lines: int = 0
        self.language_hint = language_hint or "generic"
        self._pending_stack: list[str] = []
        self._pending_first: Optional[str] = None
        self._pending_source: str = "unknown"
        self._pending_level: str = "error"

    # ── public ───────────────────────────────────────────────────────────────

    def feed(self, line: str, source: str = "stderr") -> Optional[ErrorGroup]:
        """
        Process one line.  Returns the ErrorGroup if a (new or updated)
        error was committed this call, otherwise None.
        """
        self.total_lines += 1
        stripped = line.rstrip("\n")

        if _is_stack_frame(stripped):
            if self._pending_first:
                self._pending_stack.append(stripped)
            return None

        # If we were accumulating a stack and hit a non-frame line, flush first
        committed = None
        if self._pending_first and not _is_stack_frame(stripped):
            committed = self._flush()

        if _is_error_line(stripped, self.language_hint):
            self._pending_first = stripped
            self._pending_source = source
            self._pending_level = "error"
            self._pending_stack = []
        elif _is_warning_line(stripped):
            self._pending_first = stripped
            self._pending_source = source
            self._pending_level = "warning"
            self._pending_stack = []

        return committed

    def flush(self) -> Optional[ErrorGroup]:
        """Call at end-of-stream to commit any dangling error."""
        return self._flush()

    @property
    def errors(self) -> list[ErrorGroup]:
        return [g for g in self.groups.values() if g.level == "error"]

    @property
    def warnings(self) -> list[ErrorGroup]:
        return [g for g in self.groups.values() if g.level == "warning"]

    # ── private ──────────────────────────────────────────────────────────────

    def _flush(self) -> Optional[ErrorGroup]:
        if not self._pending_first:
            return None

        key = _make_key(self._pending_first)
        now = datetime.now()

        if key in self.groups:
            grp = self.groups[key]
            grp.count += 1
            grp.occurrences.append(now)
            if self._pending_stack:
                grp.stack_lines = self._pending_stack[:]  # update with latest
        else:
            grp = ErrorGroup(
                key=key,
                first_line=self._pending_first,
                occurrences=[now],
                stack_lines=self._pending_stack[:],
                source=self._pending_source,
                level=self._pending_level,
            )
            self.groups[key] = grp

        self._pending_first = None
        self._pending_stack = []
        return grp
