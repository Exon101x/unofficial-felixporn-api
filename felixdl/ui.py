"""Terminal UI helpers for the CLI.

No third-party packages. The module uses ANSI colour and box drawing when the
terminal supports them, and falls back to plain text otherwise.

Use it as a template for other scripts:

    from felixdl import ui

    ui.banner("MY TOOL", "what it does", ["host 127.0.0.1", "v1.0"])
    ui.kv([("key", "value"), ("port", "8000")])
    ui.table(["name", "size"], [["a.mp4", "12 MB"]])
    with ui.progress(total=100, label="download") as p:
        p.update(10)
    ui.ok("done")

Colour is off when stdout is not a terminal, when TERM=dumb, or when
NO_COLOR is set (https://no-color.org). Force it with FORCE_COLOR=1.
Pass ui.disable_color() for a `--no-color` flag.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import threading
import time

__all__ = [
    "paint", "gradient", "banner", "rule", "kv", "table", "bar", "progress",
    "spinner", "ok", "warn", "fail", "info", "note", "hint", "disable_color",
    "color_enabled", "width", "shorten", "human_size",
]

# --------------------------------------------------------------------------
# colour
# --------------------------------------------------------------------------
RESET = "\033[0m"
_CODES = {
    "bold": "1", "dim": "2", "italic": "3", "underline": "4",
    "red": "31", "green": "32", "yellow": "33", "blue": "34",
    "magenta": "35", "cyan": "36", "white": "37", "grey": "90",
    "bright_red": "91", "bright_green": "92", "bright_yellow": "93",
    "bright_blue": "94", "bright_magenta": "95", "bright_cyan": "96",
}
_ANSI_RE = re.compile(r"\033\[[0-9;]*m")
_force_off = False


def _is_tty() -> bool:
    try:
        return sys.stdout.isatty()
    except Exception:
        return False


def color_enabled() -> bool:
    if _force_off:
        return False
    if os.environ.get("FORCE_COLOR") not in (None, "", "0"):
        return True
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    return _is_tty()


def disable_color() -> None:
    global _force_off
    _force_off = True


def unicode_ok() -> bool:
    enc = getattr(sys.stdout, "encoding", "") or "utf-8"
    try:
        "╭─│★✔".encode(enc)
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def paint(text: str, *styles: str) -> str:
    """Wrap text in ANSI styles: paint("hi", "bold", "cyan")."""
    if not text or not styles or not color_enabled():
        return str(text)
    codes = [_CODES[s] for s in styles if s in _CODES]
    if not codes:
        return str(text)
    return "\033[" + ";".join(codes) + "m" + str(text) + RESET


def gradient(text: str, start=(255, 79, 121), end=(255, 186, 73)) -> str:
    """Give text a left to right colour fade (24-bit terminals only)."""
    if not color_enabled():
        return text
    if os.environ.get("COLORTERM", "") not in ("truecolor", "24bit"):
        return paint(text, "bold", "magenta")
    out = []
    steps = max(len(text) - 1, 1)
    for i, ch in enumerate(text):
        f = i / steps
        rgb = tuple(round(a + (b - a) * f) for a, b in zip(start, end))
        out.append(f"\033[1;38;2;{rgb[0]};{rgb[1]};{rgb[2]}m{ch}")
    return "".join(out) + RESET


# --------------------------------------------------------------------------
# layout
# --------------------------------------------------------------------------
def width(limit: int = 100) -> int:
    cols = shutil.get_terminal_size((88, 24)).columns
    return max(40, min(cols, limit))


def visible_width(text: str) -> int:
    return len(_ANSI_RE.sub("", str(text)))


def shorten(text: str, limit: int) -> str:
    """Fit text into `limit` visible characters, with an ellipsis."""
    text = str(text)
    if visible_width(text) <= limit:
        return text
    cut = max(limit - 1, 0)
    return _ANSI_RE.sub("", text)[:cut] + ("…" if unicode_ok() else "~")


def pad(text: str, limit: int, align: str = "l") -> str:
    text = shorten(text, limit)
    fill = " " * max(limit - visible_width(text), 0)
    if align == "r":
        return fill + text
    if align == "c":
        left = len(fill) // 2
        return " " * left + text + " " * (len(fill) - left)
    return text + fill


def rule(label: str = "") -> None:
    line = "─" if unicode_ok() else "-"
    size = width()
    if not label:
        print(paint(line * size, "grey"))
        return
    head = f" {label} "
    left = 2
    print(paint(line * left, "grey") + paint(head, "bold") +
          paint(line * max(size - left - len(head), 0), "grey"))


def _box_lines() -> dict:
    if unicode_ok():
        return {"tl": "╭", "tr": "╮", "bl": "╰", "br": "╯", "h": "─", "v": "│"}
    return {"tl": "+", "tr": "+", "bl": "+", "br": "+", "h": "-", "v": "|"}


def banner(title: str, subtitle: str = "", meta: list[str] | None = None,
           inner: int | None = None) -> None:
    """Draw a rounded header box."""
    b = _box_lines()
    inner = inner or min(width() - 2, 60)
    top = b["tl"] + b["h"] * inner + b["tr"]
    bot = b["bl"] + b["h"] * inner + b["br"]
    print(paint(top, "grey"))
    body = " " + gradient(title) + paint("  " + subtitle if subtitle else "", "dim")
    print(paint(b["v"], "grey") + pad(body, inner) + paint(b["v"], "grey"))
    if meta:
        for line in meta:
            print(paint(b["v"], "grey") + " " +
                  pad(paint(line, "dim"), inner - 1) + paint(b["v"], "grey"))
    print(paint(bot, "grey"))


def kv(rows: list[tuple[str, object]], key_color: str = "cyan") -> None:
    """Two column key/value block."""
    if not rows:
        return
    pad_to = max(visible_width(k) for k, _ in rows)
    for key, value in rows:
        print(f"  {paint(pad(key, pad_to), key_color)}  {value}")


def table(headers: list[str], rows: list[list[object]],
          aligns: list[str] | None = None, title: str = "") -> None:
    """Box table that shrinks to the terminal width."""
    b = _box_lines()
    headers = [str(h) for h in headers]
    rows = [[str(c) for c in row] for row in rows]
    cols = len(headers)
    aligns = aligns or ["l"] * cols
    if not rows:
        print(paint("  (no rows)", "dim"))
        return

    natural = [
        max([visible_width(headers[i])] + [visible_width(r[i]) for r in rows])
        for i in range(cols)
    ]
    room = width() - 2 - cols * 2 - (cols - 1) * 3
    while sum(natural) > room:
        big = max(range(cols), key=lambda i: natural[i])
        if natural[big] <= 6:
            break
        natural[big] -= 1

    if title:
        print("  " + paint(title, "bold"))

    def sep(left: str, mid: str, right: str) -> str:
        parts = [b["h"] * (n + 2) for n in natural]
        return left + mid.join(parts) + right

    def line(cells: list[str], styles: list[str] | None = None) -> str:
        out = []
        for i, cell in enumerate(cells):
            text = pad(cell, natural[i], aligns[i])
            out.append(" " + (paint(text, styles[i]) if styles else text) + " ")
        bar_char = paint(b["v"], "grey")
        return bar_char + bar_char.join(out) + bar_char

    print(paint(sep(b["tl"], "┬", b["tr"]), "grey"))
    print(line(headers, ["bold"] * cols))
    print(paint(sep("├", "┼", "┤"), "grey"))
    for row in rows:
        print(line(row))
    print(paint(sep(b["bl"], "┴", b["br"]), "grey"))


def bar(fraction: float, cells: int = 28) -> str:
    """A filled progress bar, coloured by progress."""
    fraction = min(max(fraction, 0.0), 1.0)
    full = int(fraction * cells)
    if unicode_ok():
        filled, empty = "█" * full, "░" * (cells - full)
    else:
        filled, empty = "#" * full, "." * (cells - full)
    colour = "green" if fraction >= 1 else "cyan"
    return paint(filled, colour) + paint(empty, "grey")


# --------------------------------------------------------------------------
# live widgets
# --------------------------------------------------------------------------
class progress:
    """Context manager with a single updating progress line.

    with progress(total=size, label="download") as p:
        p.update(n_chunk)
    """

    def __init__(self, total: float = 0, label: str = "", cells: int = 26):
        self.total = float(total or 0)
        self.done = 0.0
        self.label = label
        self.cells = cells
        self.started = time.time()
        self._last = -1.0
        self._tty = _is_tty()

    def __enter__(self) -> "progress":
        if self.label and not self._tty:
            print(f"{self.label} ...")
        return self

    def update(self, amount: float) -> None:
        self.done += amount
        frac = (self.done / self.total) if self.total else 0.0
        if not self._tty:
            if frac - self._last >= 0.25:
                self._last = frac
                print(f"  {frac * 100:5.1f}%  {human_size(self.done)}")
            return
        elapsed = max(time.time() - self.started, 0.001)
        speed = self.done / elapsed
        if self.total:
            tail = (f"{pad(human_size(self.done), 9, 'r')} / {human_size(self.total)}"
                    f"  {pad(human_size(speed) + '/s', 11, 'r')}")
        else:
            tail = f"{pad(human_size(self.done), 9, 'r')}  {pad(human_size(speed) + '/s', 11, 'r')}"
        line = (f"  {paint(pad(self.label, 9), 'bold')} {bar(frac, self.cells)} "
                f"{pad(f'{frac * 100:3.0f}%', 4, 'r')}  {tail}")
        print("\r\033[K" + line, end="", flush=True)

    def __exit__(self, *exc) -> None:
        if self._tty:
            print("\r\033[K", end="")
        elif self.total:
            print(f"  {self.done / self.total * 100:5.1f}%  done")


class spinner:
    """Context manager with a braille spinner; prints the label when quiet."""

    FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

    def __init__(self, label: str):
        self.label = label
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def __enter__(self) -> "spinner":
        # stderr keeps stdout clean for pipes and --json
        if not _is_tty() or not unicode_ok():
            print(f"  {paint('›', 'grey')} {self.label}", file=sys.stderr, flush=True)
            return self
        self._thread = threading.Thread(target=self._spin, daemon=True)
        self._thread.start()
        return self

    def _spin(self) -> None:
        i = 0
        while not self._stop.is_set():
            frame = self.FRAMES[i % len(self.FRAMES)]
            print(f"\r\033[K  {paint(frame, 'magenta')} {paint(self.label, 'dim')}",
                  end="", flush=True, file=sys.stderr)
            i += 1
            time.sleep(0.09)

    def __exit__(self, *exc) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
            print("\r\033[K", end="", file=sys.stderr)


# --------------------------------------------------------------------------
# messages
# --------------------------------------------------------------------------
def _symbol(ascii_char: str, uni_char: str) -> str:
    return uni_char if unicode_ok() else ascii_char


def ok(message: str) -> None:
    print(f"  {paint(_symbol('+', '✔'), 'green')} {message}")


def warn(message: str) -> None:
    print(f"  {paint(_symbol('!', '▲'), 'yellow')} {paint(message, 'yellow')}")


def fail(message: str) -> None:
    print(f"  {paint(_symbol('x', '✖'), 'red')} {paint(message, 'red')}")


def info(message: str) -> None:
    print(f"  {paint(_symbol('i', 'ℹ'), 'blue')} {message}")


def note(message: str) -> None:
    print(paint(message, "dim"))


def hint(label: str, command: str) -> None:
    """One dim line that shows a command to copy."""
    arrow = "→" if unicode_ok() else "->"
    print(f"  {paint(arrow, 'grey')} {paint(label, 'dim')}  {paint(command, 'bold')}")


def human_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} GB"
