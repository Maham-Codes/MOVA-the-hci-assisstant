"""Windows overlays for spotlight, dwell feedback and comfort reminders."""

import math
import tkinter as tk
import ctypes

import customtkinter as ctk

import pyautogui


BG = '#0B0F10'
CARD = '#151C1B'
RUST = '#C9784A'
AMBER = '#E0A16D'
TEAL = '#79C7B6'
TEXT = '#F5F1EA'
MUTED = '#C2C8C4'
FOCUS = '#F4C66A'

COLOURS = {
    'Rust': RUST,
    'Amber': AMBER,
    'Teal': TEAL,
    'Ivory': TEXT,
}


class BreakReminder(ctk.CTkToplevel):
    """A small non-blocking reminder used by one Dashboard after() loop."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title('MOVA comfort reminder')
        self.geometry('470x220')
        self.attributes('-topmost', True)
        self.configure(fg_color=BG)
        self.protocol('WM_DELETE_WINDOW', self.dismiss)
        frame = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14,
                             border_width=1, border_color='#2C3835')
        frame.pack(fill='both', expand=True, padx=12, pady=12)
        ctk.CTkLabel(frame, text='Time for a little break?',
                     font=('Segoe UI Semibold', 20), text_color=TEXT).pack(
                         anchor='w', padx=18, pady=(14, 6))
        ctk.CTkLabel(frame,
                     text="You've been using MOVA for a while. Take a moment to relax if you need one.",
                     wraplength=420, justify='left', font=('Segoe UI', 15),
                     text_color=MUTED).pack(anchor='w', padx=18, pady=(0, 14))
        row = ctk.CTkFrame(frame, fg_color='transparent')
        row.pack(fill='x', padx=18, pady=(4, 14))
        ctk.CTkButton(row, text='Take a break', command=self.take_break,
                      fg_color=RUST, text_color='#1A0E08',
                      hover_color='#D88B5C', height=42).pack(side='left', padx=(0, 6))
        ctk.CTkButton(row, text='Remind later', command=self.remind_later,
                      fg_color='#202927', text_color=TEXT,
                      hover_color='#2A3532', height=42).pack(side='left', padx=6)
        ctk.CTkButton(row, text='Dismiss', command=self.dismiss,
                      fg_color='#202927', text_color=TEXT,
                      hover_color='#2A3532', height=42).pack(side='left', padx=6)

    def take_break(self):
        self.app.reset_break_reminder()
        self.destroy()

    def remind_later(self):
        self.app.snooze_break_reminder()
        self.destroy()

    def dismiss(self):
        self.app.reset_break_reminder()
        try:
            self.destroy()
        except Exception:
            pass


class CursorOverlay(ctk.CTkToplevel):
    """Transparent, top-most cursor rings; never handles mouse or keyboard input."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.running = True
        self.confirm_until = 0
        self.last_dwell_fired = False
        self.overrideredirect(True)
        self.configure(fg_color=BG)
        self.attributes('-topmost', True)
        self.attributes('-alpha', 0.92)
        try:
            self.attributes('-transparentcolor', BG)
        except Exception:
            pass
        self.withdraw()

        self.canvas = tk.Canvas(self, highlightthickness=0, bg=BG,
                                width=180, height=180, bd=0)
        self.canvas.pack()
        self.geometry('180x180+0+0')
        self.make_click_through()
        self.after(50, self.refresh)
        return
    def make_click_through(self):
        try:
            self.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id()) or self.winfo_id()
            GWL_EXSTYLE = -20
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_TOOLWINDOW = 0x00000080
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_LAYERED = 0x00080000
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(
                hwnd, GWL_EXSTYLE,
                style | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED
            )
            # Make the canvas background genuinely hit-test transparent on
            # Windows.  This keeps the visible ring above the keyboard while
            # allowing the keyboard beneath the transparent pixels to receive
            # the gesture click.
            COLORREF_BG = 0x00100F0B  # #0B0F10 in Windows BGR order
            ctypes.windll.user32.SetLayeredWindowAttributes(hwnd, COLORREF_BG, 0, 0x00000001)
        except Exception:
            pass

    def close_overlay(self):
        self.running = False
        try:
            self.destroy()
        except Exception:
            pass

    def refresh(self):
        if not self.running or not self.winfo_exists():
            return
        engine_actions = getattr(self.app.engine, 'actions', None)
        if (getattr(engine_actions, 'keyboard_open', False)
                or self._keyboard_visible()):
            # The native OSK must own z-order and hit-testing while it is open.
            # A Tk overlay above it can make gesture clicks appear frozen even
            # though tracking is still producing detections.
            if self.winfo_viewable():
                self.withdraw()
            self.after(50, self.refresh)
            return

        cfg = self.app.cfg.data
        pos = pyautogui.position()
        size = 180
        x = pos.x - size // 2
        y = pos.y - size // 2
        try:
            self.geometry(f'{size}x{size}+{x}+{y}')
            # The native Windows keyboard can raise itself above Tk windows.
            # Reassert the overlay's top-most, non-activating position so the
            # cursor ring remains visible while the keyboard still receives
            # clicks through the overlay.
            self.attributes('-topmost', True)
            self.lift()
        except Exception:
            pass

        dwell = self.app.engine.dwell_state()
        spotlight_enabled = bool(cfg.get('spotlight_enabled', True))
        feedback_enabled = bool(cfg.get('dwell_feedback_enabled', True))
        dwell_enabled = bool(cfg.get('dwell_enabled', False))

        if dwell['fired'] and not self.last_dwell_fired:
            self.confirm_until = self.app._now_ms() + 260
        self.last_dwell_fired = bool(dwell['fired'])

        self.canvas.delete('all')
        cx = cy = size // 2

        if spotlight_enabled:
            ring = max(18, min(120, int(cfg.get('spotlight_size', 44))))
            colour = COLOURS.get(cfg.get('spotlight_color', 'Teal'), TEAL)
            pulse = 2 if dwell['fired'] and self.app._now_ms() < self.confirm_until else 0
            self.canvas.create_oval(cx-ring//2-pulse, cy-ring//2-pulse,
                                    cx+ring//2+pulse, cy+ring//2+pulse,
                                    outline=colour, width=3)

        if dwell_enabled and feedback_enabled and dwell['active']:
            indicator = max(24, min(140, int(cfg.get('dwell_indicator_size', 54))))
            colour = COLOURS.get(cfg.get('dwell_indicator_color', 'Amber'), AMBER)
            progress = max(0.0, min(1.0, dwell['progress']))
            self.canvas.create_arc(cx-indicator//2, cy-indicator//2,
                                   cx+indicator//2, cy+indicator//2,
                                   start=90, extent=-359.9*progress,
                                   style='arc', outline=colour, width=4)
        elif self.app._now_ms() < self.confirm_until:
            radius = 30
            self.canvas.create_oval(cx-radius, cy-radius, cx+radius, cy+radius,
                                    outline=FOCUS, width=2)

        should_show = spotlight_enabled or (dwell_enabled and feedback_enabled)
        if should_show:
            if not self.winfo_viewable():
                self.deiconify()
        else:
            if self.winfo_viewable():
                self.withdraw()

        self.after(50, self.refresh)

    @staticmethod
    def _keyboard_visible():
        """Return whether the native Windows on-screen keyboard is visible."""
        try:
            user32 = ctypes.windll.user32
            handles = [
                user32.FindWindowW('OSKMainClass', None),
                user32.FindWindowW('IPTip_Main_Window', None),
                user32.FindWindowW(None, 'On-Screen Keyboard'),
                user32.FindWindowW(None, 'Touch keyboard'),
            ]
            return any(hwnd and user32.IsWindowVisible(hwnd) for hwnd in handles)
        except Exception:
            return False

