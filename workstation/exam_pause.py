"""A reversible exam overlay in the student's Windows desktop session."""

BACKGROUND = "#f8f9fa"
SURFACE = "#ffffff"
TEXT = "#202124"
MUTED = "#6b6e74"
BORDER = "#e6e7e9"


def pause_reason(reason):
    name = " ".join((reason or "").split())[:80]
    if not name:
        return ""
    if name.casefold() == "usb storage inserted":
        return "USB storage inserted"
    if name.casefold() in {"notepad", "notepad.exe"}:
        return "Notepad detected"
    return f"{name} detected"


def draw_pause(canvas, width, height, reason):
    """Draw the pause with Velarora's light dashboard colors and spacing."""
    canvas.delete("all")
    canvas.create_rectangle(0, 0, width, 64, outline="", fill=SURFACE)
    canvas.create_line(0, 64, width, 64, fill=BORDER)
    canvas.create_text(28, 32, anchor="w", text="Velarora",
                       fill=TEXT, font=("Segoe UI", 15, "bold"))

    center_x, center_y = width / 2, (height + 64) / 2
    card_width = min(508, width - 48)
    left, right = center_x - card_width / 2, center_x + card_width / 2
    top, bottom = center_y - 126, center_y + 126
    radius = 16
    canvas.create_polygon(
        left + radius, top, right - radius, top, right, top,
        right, top + radius, right, bottom - radius, right, bottom,
        right - radius, bottom, left + radius, bottom, left, bottom,
        left, bottom - radius, left, top + radius, left, top,
        smooth=True, outline=BORDER, fill=SURFACE,
    )
    icon_top = top + 31
    canvas.create_oval(center_x - 23, icon_top, center_x + 23, icon_top + 46,
                       outline="", fill="#f0f1f3")
    for offset in (-6, 6):
        canvas.create_line(center_x + offset, icon_top + 15, center_x + offset,
                           icon_top + 31, fill="#171719", width=3, capstyle="round")
    canvas.create_text(center_x, top + 104, text="Exam paused", fill=TEXT,
                       font=("Segoe UI", 22, "bold"))
    if reason:
        canvas.create_text(center_x, top + 146, text=reason, fill=TEXT,
                           font=("Segoe UI", 12, "bold"), width=card_width - 48)
    canvas.create_text(center_x, top + (191 if reason else 161),
                       text="Your teacher can resume this screen.", fill=MUTED,
                       font=("Segoe UI", 11), width=card_width - 48, justify="center")


class ExamPause:
    def __init__(self):
        self._window = None

    @property
    def active(self):
        return self._window is not None

    def set(self, active, reason=None):
        if active and self._window is None:
            import tkinter as tk

            # Keep this separate from the portable launcher's Tk interpreter.
            window = tk.Tk()
            try:
                window.title("Velarora — Exam paused")
                window.configure(bg=BACKGROUND)
                window.attributes("-fullscreen", True)
                window.attributes("-topmost", True)
                window.protocol("WM_DELETE_WINDOW", lambda: None)
                canvas = tk.Canvas(window, bg=BACKGROUND, highlightthickness=0)
                canvas.pack(fill="both", expand=True)
                display_reason = pause_reason(reason)
                canvas.bind("<Configure>",
                            lambda event: draw_pause(canvas, event.width, event.height, display_reason))
                window.update()
                window.focus_force()
            except Exception:
                window.destroy()
                raise
            self._window = window
        elif not active and self._window is not None:
            self._window.destroy()
            self._window = None
        elif self._window is not None:
            self._window.update()
