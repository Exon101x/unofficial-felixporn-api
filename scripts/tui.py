"""Guided terminal flow for the API CLI.

Start it with `python scripts/cli.py` and no command. The flow is:

    paste a link  ->  pick a quality  ->  choose a file name  ->  watch the bar

Arrow keys and Enter work in a real terminal. A numbered menu is used when the
input is a pipe, so the flow also works from a script.
"""
from __future__ import annotations

import os
import select
import sys

import ui


# --------------------------------------------------------------------------
# keys
# --------------------------------------------------------------------------
def _read_key() -> str:
    """One key press as a short name. Empty string when there is no terminal."""
    if not sys.stdin.isatty():
        return ""
    if os.name == "nt":  # pragma: no cover - windows console
        import msvcrt
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            nxt = msvcrt.getwch()
            return {"H": "up", "P": "down"}.get(nxt, "")
        return {"\r": "enter", "\x03": "quit", "\x1b": "back"}.get(ch, ch)

    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        # os.read, not sys.stdin.read: the text wrapper keeps its own buffer
        ch = os.read(fd, 1)
        if ch == b"\x1b":
            seq = b""
            if select.select([fd], [], [], 0.03)[0]:
                seq = os.read(fd, 1)
                if seq == b"[" and select.select([fd], [], [], 0.03)[0]:
                    seq += os.read(fd, 1)
            return {b"[A": "up", b"[B": "down",
                    b"[C": "right", b"[D": "left"}.get(seq, "back")
        if ch in (b"\r", b"\n"):
            return "enter"
        if ch == b"\x03":
            return "quit"
        return ch.decode("utf-8", "replace")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


# --------------------------------------------------------------------------
# widgets
# --------------------------------------------------------------------------
class Menu:
    """A small list with a pointer. Returns the chosen value, or None."""

    def __init__(self, labels: list[str], values: list[str], title: str = "",
                 index: int = 0, footer: str = "up/down move · Enter pick · q back"):
        self.labels = labels
        self.values = values
        self.title = title
        self.index = max(0, min(index, len(labels) - 1))
        self.footer = footer
        self._lines = 0

    def run(self) -> str | None:
        if not sys.stdin.isatty():
            return self._numbered()
        try:
            return self._interactive()
        except (KeyboardInterrupt, EOFError):
            return None

    # -- simple fallback for pipes -----------------------------------------
    def _numbered(self) -> str | None:
        if self.title:
            print("  " + ui.paint(self.title, "bold"))
        for i, label in enumerate(self.labels, 1):
            print(f"    {i:>2}) {label}")
        ui.note("    (Enter = best, q = back)")
        try:
            raw = input("  pick: ").strip().lower()
        except EOFError:
            return None
        if raw in ("", "q", "quit", "back"):
            return self.values[self.index] if raw == "" else None
        if raw.isdigit() and 1 <= int(raw) <= len(self.labels):
            return self.values[int(raw) - 1]
        ui.warn("pick a number from the list")
        return None

    # -- arrow key menu ----------------------------------------------------
    def _draw(self) -> None:
        out = []
        if self.title:
            out.append("  " + ui.paint(self.title, "bold"))
        for i, label in enumerate(self.labels):
            here = i == self.index
            pointer = ui.paint("›", "magenta", "bold") if here else " "
            num = ui.paint(f"{i + 1}", "grey")
            body = ui.paint(label, "bold", "cyan") if here else label
            out.append(f"  {pointer} {num}  {body}")
        out.append("  " + ui.paint(self.footer, "dim"))
        sys.stdout.write("\n".join(out) + "\n")
        sys.stdout.flush()
        self._lines = len(out)

    def _clear(self) -> None:
        if self._lines:
            sys.stdout.write(f"\033[{self._lines}F\033[J")
            sys.stdout.flush()

    def _interactive(self) -> str | None:
        self._draw()
        while True:
            key = _read_key()
            if key in ("up", "k"):
                self.index = max(self.index - 1, 0)
            elif key in ("down", "j", "tab"):
                self.index = min(self.index + 1, len(self.labels) - 1)
            elif key == "enter":
                return self.values[self.index]
            elif key in ("q", "back", "quit"):
                return None
            elif key.isdigit():
                pos = int(key) - 1
                if 0 <= pos < len(self.labels):
                    self.index = pos
                    return self.values[pos]
            else:
                continue
            self._clear()
            self._draw()


def ask(label: str, default: str = "") -> str:
    """One line with a coloured prompt. Empty answer returns the default."""
    mark = ui.paint("?", "magenta", "bold")
    shown = f"  {mark} {label}"
    if default:
        shown += " " + ui.paint(f"[{default}]", "dim")
    shown += "  "
    try:
        raw = input(shown).strip()
    except EOFError:
        return default
    return raw or default


def confirm(label: str, default: bool = False) -> bool:
    tail = "[Y/n]" if default else "[y/N]"
    mark = ui.paint("?", "magenta", "bold")
    try:
        raw = input(f"  {mark} {label} {ui.paint(tail, 'dim')}  ").strip().lower()
    except EOFError:
        return default
    if not raw:
        return default
    return raw in ("y", "yes")


# --------------------------------------------------------------------------
# flow
# --------------------------------------------------------------------------
def wizard(resolve, download, explain, api: str) -> None:
    """Run the guided flow.

    resolve(target) -> info dict
    download(info, quality, path) -> (size in bytes, seconds)
    explain(exc) -> (message, hint)
    """
    ui.banner("FELIXPORN API", "download wizard",
              [f"api   {api}", "range-aware stream helpers"])
    print()
    ui.note("  Paste a link, a slug or an id. Press Enter on an empty line to quit.")

    while True:
        print()
        target = ask("video link").strip().strip("\"'")
        if not target:
            ui.note("  bye")
            return

        try:
            with ui.spinner("reading the page"):
                info = resolve(target)
        except Exception as exc:
            message, hint = explain(exc)
            ui.fail(message)
            if hint:
                ui.hint("try", hint)
            continue

        print()
        print("  " + ui.paint(info["title"], "bold"))
        line = f"  {info['slug']}  ·  id {info['id']}"
        if info.get("categories"):
            line += "  ·  " + ", ".join(info["categories"][:3])
        ui.note(line)
        print()

        qualities = info.get("qualities", [])
        if not qualities:
            ui.warn("this video has no qualities")
            continue

        best = len(qualities) - 1
        labels = []
        for i, q in enumerate(qualities):
            tag = "best" if i == best else ""
            labels.append(f"{q['label']:>4}p   {ui.paint(tag, 'green')}")

        keys = f"1-{min(9, len(qualities))}"
        picked = Menu(labels, [q["label"] for q in qualities],
                      title="Choose a quality", index=best,
                      footer=f"up/down move · {keys} pick · Enter pick · q back").run()
        if picked is None:
            continue

        default_name = f"{info['slug']}-{picked}.mp4"
        out = ask("save as", default_name)
        if not out.lower().endswith(".mp4"):
            out += ".mp4"

        print()
        try:
            size, seconds = download(info, picked, out)
        except Exception as exc:
            message, hint = explain(exc)
            ui.fail(message)
            if hint:
                ui.hint("try", hint)
            continue

        print()
        ui.ok(f"saved {ui.paint(os.path.abspath(out), 'bold')}  "
              f"{ui.paint(ui.human_size(size), 'cyan')}  in {seconds:.1f}s")

        if not confirm("Download another video?", default=False):
            ui.note("  bye")
            return
