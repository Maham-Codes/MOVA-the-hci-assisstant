"""MOVA three tab dashboard and always on top compact monitor."""
import tkinter as tk
import customtkinter as ctk
import time
from PIL import Image
from .config import ACTIONS
from .calibration import friendly_name, propose_bindings
from .custom_gestures import MESSAGES as RECORDING_MESSAGES

RECORDING_ERROR = RECORDING_MESSAGES['error']

# ---- MOVA visual identity (matches the Beyond the Cursor introduction) --------------
BG = '#0B0F10'              # main background
CARD = '#151C1B'            # cards and panels
SURFACE = '#202927'         # elevated surfaces: inputs, secondary buttons, tracks
SURFACE_HOVER = '#2A3532'
BORDER = '#2C3835'          # subtle panel and control borders
RUST = '#C9784A'            # primary accent: MOVA's identity and primary actions
RUST_HOVER = '#D88B5C'
RUST_DEEP = '#9E5530'       # rust behind light text (contrast 4.9:1)
ON_RUST = '#1A0E08'         # text on rust buttons (contrast 5.6:1)
AMBER = '#E0A16D'           # important highlights: countdowns, notes, values
TEAL = '#79C7B6'            # positive states and live signals
TEXT = '#F5F1EA'
MUTED = '#C2C8C4'
FOCUS = '#F4C66A'           # keyboard focus ring
DANGER_BG = '#3A2421'
DANGER_HOVER = '#4A2C28'
DANGER_BORDER = '#7A4237'
DANGER_TEXT = '#F4CBC2'
DISABLED_BG = '#1C2422'
DISABLED_TEXT = '#7F8A86'
ACCENT = RUST               # kept for compatibility with older references
STRONG = TEAL
USABLE = AMBER
QUIET = '#8E9995'
FONT = 'Segoe UI'
FONT_SEMI = 'Segoe UI Semibold'

ACTION_LABELS = {'switch_apps': 'Switch apps (Alt+Tab)', 'keyboard': 'On-screen keyboard'}
STATUS_LABELS = {'strong': 'Strong', 'weak': 'Needs practice', 'unavailable': 'Not detected'}
STATUS_COLORS = {'strong': STRONG, 'weak': USABLE, 'unavailable': QUIET}
# Large targets so every control is easy to hit with a head cursor or dwell click.
BIG_BUTTON = {'width': 170, 'height': 56}

# Reusable control styles. Only colours, corners and fonts live here; behaviour stays at each call.
PRIMARY = dict(fg_color=RUST, hover_color=RUST_HOVER, text_color=ON_RUST,
               text_color_disabled=DISABLED_TEXT, corner_radius=12)
SECONDARY = dict(fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT, border_width=1,
                 border_color=BORDER, text_color_disabled=DISABLED_TEXT, corner_radius=12)
DANGER = dict(fg_color=DANGER_BG, hover_color=DANGER_HOVER, text_color=DANGER_TEXT, border_width=1,
              border_color=DANGER_BORDER, text_color_disabled=DISABLED_TEXT, corner_radius=12)
DISABLED = dict(fg_color=DISABLED_BG, hover_color=DISABLED_BG, text_color=DISABLED_TEXT,
                text_color_disabled=DISABLED_TEXT, corner_radius=12)
CARD_STYLE = dict(fg_color=CARD, corner_radius=16, border_width=1, border_color=BORDER)
SEGMENTED = dict(fg_color=SURFACE, selected_color=RUST_DEEP, selected_hover_color='#B0613A',
                 unselected_color=SURFACE, unselected_hover_color=SURFACE_HOVER, text_color=TEXT,
                 corner_radius=10)
OPTION = dict(fg_color=SURFACE, button_color=SURFACE_HOVER, button_hover_color='#34413D',
              text_color=TEXT, dropdown_fg_color=CARD, dropdown_hover_color=SURFACE,
              dropdown_text_color=TEXT, corner_radius=10, font=(FONT, 14), dropdown_font=(FONT, 14))
SWITCH = dict(progress_color=TEAL, fg_color='#65726E', button_color=TEXT, button_hover_color='#FFFFFF',
              text_color=TEXT, font=(FONT, 15))
SLIDER = dict(fg_color=SURFACE, progress_color=RUST, button_color='#EDE6DC', button_hover_color=AMBER)
PROGRESS = dict(fg_color=SURFACE)
ENTRY = dict(fg_color=SURFACE, border_color=BORDER, border_width=2, text_color=TEXT,
             placeholder_text_color='#9AA4A0', corner_radius=12, font=(FONT, 15))

# One readable default typeface and size for every label that does not set its own.
try:
    ctk.ThemeManager.theme['CTkFont'].update(family=FONT, size=14)
except Exception:
    pass


def action_label(action):
    return ACTION_LABELS.get(action, action.replace('_', ' ').capitalize())


def gesture_label(name):
    """Built-in gestures keep their key; taught gestures are shown with a star."""
    return '\u2605 ' + name[len('custom:'):] if name.startswith('custom:') else name


def get_camera_devices():
    """Return Windows camera names when PyGrabber is available."""
    try:
        from pygrabber.dshow_graph import FilterGraph
        return FilterGraph().get_input_devices()
    except Exception:
        return []


# ---- Keyboard accessibility -------------------------------------------------------
# CustomTkinter controls are drawn on canvases and are skipped by Tab by default. These
# helpers make every button, switch, menu, segmented control, slider and text field reachable
# with Tab / Shift+Tab, show a visible focus ring, and let Enter / Space / arrow keys operate
# them. They only add key bindings and focus styling; each control still runs its own command.
FOCUS_RING = 3
_CONTROLS = (ctk.CTkButton, ctk.CTkSwitch, ctk.CTkOptionMenu, ctk.CTkSegmentedButton, ctk.CTkSlider)


def _surface_of(widget):
    """Colour behind a widget, so its focus ring is invisible until it has focus."""
    master = widget.master
    while master is not None:
        try:
            color = master.cget('fg_color')
        except Exception:
            color = None
        if color and color != 'transparent':
            if isinstance(color, (list, tuple)):
                color = color[1]
            return color
        master = master.master
    return BG


def _is_disabled(widget):
    try:
        return str(widget.cget('state')) == 'disabled'
    except Exception:
        return False


def _press(widget):
    """Enter / Space: do what a click does."""
    if _is_disabled(widget):
        return 'break'
    if isinstance(widget, ctk.CTkButton):
        widget.invoke()
    elif isinstance(widget, ctk.CTkSwitch):
        widget.toggle()
    elif isinstance(widget, ctk.CTkOptionMenu):
        opener = getattr(widget, '_open_dropdown_menu', None) or getattr(widget, '_clicked', None)
        if opener is not None:
            opener()
    return 'break'


def _step(widget, delta):
    """Arrow keys: move a segmented control or slider by one step, like a click would.
    Dropdown menus are not stepped: each step would run their command (the Gestures page
    clears other gestures that use the chosen action), so arrows open the list instead."""
    if _is_disabled(widget):
        return 'break'
    if isinstance(widget, ctk.CTkSegmentedButton):
        values = list(widget.cget('values'))
        if not values:
            return 'break'
        current = widget.get()
        index = values.index(current) if current in values else 0
        index = (index + delta) % len(values)
        if values[index] != current:
            widget.set(values[index])
            command = widget.cget('command')
            if command is not None:
                command(values[index])
    elif isinstance(widget, ctk.CTkSlider):
        low, high = float(widget.cget('from_')), float(widget.cget('to'))
        widget.set(widget.get() + delta * (high - low) / 40.0)
        command = widget.cget('command')
        if command is not None:
            command(widget.get())
    return 'break'


class _InnerSize:
    def __init__(self, width, height):
        self.width, self.height = width, height


def _fit_inside_ring(widget):
    """The focus ring takes FOCUS_RING pixels on every side of the control's frame. CustomTkinter
    sizes its drawing from the frame's full size, which would clip the right and bottom edges,
    so its own resize handler is re-bound to receive the size inside the ring."""
    resize = getattr(widget, '_update_dimensions_event', None)
    if resize is None:
        return
    inset = 2 * FOCUS_RING
    tk.Frame.bind(widget, '<Configure>',
                  lambda e: resize(_InnerSize(max(1, e.width - inset), max(1, e.height - inset))))
    width, height = widget.winfo_width(), widget.winfo_height()
    if width > 1 and height > 1:
        resize(_InnerSize(max(1, width - inset), max(1, height - inset)))


def _prepare_control(widget, on_focus):
    if not getattr(widget, '_mova_a11y', False):
        widget._mova_a11y = True
        tk.Frame.configure(widget, highlightthickness=FOCUS_RING, highlightcolor=FOCUS,
                           highlightbackground=_surface_of(widget))
        _fit_inside_ring(widget)
        keys = ['<Return>', '<KP_Enter>', '<space>']
        if isinstance(widget, ctk.CTkOptionMenu):
            keys += ['<Down>', '<Up>']          # open the list; choose with arrows + Enter, Escape closes
        for key in keys:
            tk.Frame.bind(widget, key, lambda _e, w=widget: _press(w), '+')
        if isinstance(widget, (ctk.CTkSlider, ctk.CTkSegmentedButton)):
            for key, delta in (('<Left>', -1), ('<Up>', -1), ('<Right>', 1), ('<Down>', 1)):
                tk.Frame.bind(widget, key, lambda _e, w=widget, d=delta: _step(w, d), '+')
        if on_focus is not None:
            tk.Frame.bind(widget, '<FocusIn>', lambda _e, w=widget: on_focus(w), '+')
    # Disabled controls are skipped by Tab. Only touch the frame when the value actually changes:
    # any tk.Frame.configure() makes Tk re-request the frame's own size, which briefly shrinks the
    # control by the focus ring, redraws it twice and shifts the layout (the 300 ms flicker).
    wanted = '0' if _is_disabled(widget) else '1'
    if str(tk.Frame.cget(widget, 'takefocus')) != wanted:
        tk.Frame.configure(widget, takefocus=wanted)


def _prepare_entry(entry, on_focus):
    if getattr(entry, '_mova_a11y', False):
        return
    entry._mova_a11y = True
    inner = getattr(entry, '_entry', None)
    if inner is None:
        return
    resting = entry.cget('border_color')
    inner.bind('<FocusIn>', lambda _e: entry.configure(border_color=FOCUS), '+')
    inner.bind('<FocusOut>', lambda _e: entry.configure(border_color=resting), '+')
    if on_focus is not None:
        inner.bind('<FocusIn>', lambda _e: on_focus(entry), '+')


def make_accessible(root, on_focus=None):
    """Give every control under root keyboard access and a focus ring. Safe to call repeatedly."""
    stack = [root]
    while stack:
        widget = stack.pop()
        try:
            if isinstance(widget, ctk.CTkEntry):
                _prepare_entry(widget, on_focus)
                continue
            if isinstance(widget, _CONTROLS):
                _prepare_control(widget, on_focus)
                continue
            stack.extend(widget.winfo_children())
        except Exception:
            continue


class Monitor(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title('MOVA floating monitor')
        self.geometry('310x206')
        self.attributes('-topmost', True)
        self.configure(fg_color=BG)
        self.protocol('WM_DELETE_WINDOW', self.app.restore)
        self.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(self, text='MOVA   \u00b7   LIVE MONITOR', font=(FONT_SEMI,13), text_color=RUST, height=22).grid(row=0,column=0,pady=(10,0))
        self.state_label = ctk.CTkLabel(self, text='Standby',text_color=MUTED, font=(FONT,13), height=22)
        self.state_label.grid(row=1,column=0)
        self.gesture = ctk.CTkLabel(self, text='Waiting for gesture',font=(FONT_SEMI,16), text_color=TEXT, height=26)
        self.gesture.grid(row=2,column=0)
        self.bar = ctk.CTkProgressBar(self, width=264, height=10, progress_color=TEAL, **PROGRESS)
        self.bar.set(0); self.bar.grid(row=3,column=0,pady=(5,3))
        self.action = ctk.CTkLabel(self, text='Last action: None', text_color=MUTED, font=(FONT,13), height=22)
        self.action.grid(row=4,column=0)
        buttons = ctk.CTkFrame(self,fg_color='transparent')
        buttons.grid(row=5,column=0,pady=(6,8))
        ctk.CTkButton(buttons,text='Pause / Resume',width=138,height=40,font=(FONT_SEMI,14),command=app.engine.toggle_pause,**SECONDARY).pack(side='left',padx=4)
        ctk.CTkButton(buttons,text='Dashboard',width=114,height=40,font=(FONT_SEMI,14),command=app.restore,**PRIMARY).pack(side='left',padx=4)
        make_accessible(self)
        self.withdraw()
        self.after(100,self.refresh)

    def show(self):
        self.update_idletasks()
        self.geometry(f'310x206+18+{max(0,self.winfo_screenheight()-270)}')
        self.deiconify()

    def refresh(self):
        if not self.winfo_exists(): return
        state,_ = self.app.engine.snapshot()
        self.state_label.configure(text=f'{state.mode.upper()} MODE   |   {state.state}')
        self.gesture.configure(text=state.gesture)
        self.bar.set(state.strength)
        self.action.configure(text=f'Last action: {state.action}')
        self.after(100,self.refresh)

class AbilityMap:
    """Ability Map page: guided calibration, body map and suggested controls."""

    def __init__(self, app):
        self.app = app
        self.engine = app.engine
        self.cfg = app.cfg
        self.alive = False
        self.job = None
        self.record_job = None
        self.live_job = None
        self.results = None
        self.results_mode = None
        self.proposal = None
        self.note = ''
        self.live_bars = {}
        self.name_var = tk.StringVar()

    # ---- lifecycle ---------------------------------------------------------------
    def mode(self):
        return self.cfg.data['active_mode']

    def leave(self):
        """Called whenever another page replaces this one; captures never outlive the page."""
        self.alive = False
        for job in (self.job, self.record_job, self.live_job):
            if job is not None:
                self.app.after_cancel(job)
        self.job = self.record_job = self.live_job = None
        self.engine.cancel_calibration()
        self.engine.cancel_recording()

    def build(self):
        app = self.app
        self.alive = True
        app.heading('Ability Map', 'MOVA will learn what your body can do. Just try each movement \u2014 skip anything that\u2019s uncomfortable.')
        self.top = app.panel()
        self.capture_box = ctk.CTkFrame(app.content, fg_color='transparent', width=0, height=0)
        self.capture_box.pack(fill='x')
        self.result_box = ctk.CTkFrame(app.content, fg_color='transparent', width=0, height=0)
        self.result_box.pack(fill='x')
        self.teach_box = ctk.CTkFrame(app.content, fg_color='transparent', width=0, height=0)
        self.teach_box.pack(fill='x')
        self.render_top()
        self.render_results()
        self.render_teach()
        self.poll_live()

    @staticmethod
    def clear(frame):
        for child in frame.winfo_children():
            child.destroy()
        # An emptied Tk frame keeps its old height unless told otherwise.
        frame.configure(height=1)

    # ---- top card ----------------------------------------------------------------
    def render_top(self, busy=False):
        self.clear(self.top)
        mode = self.mode()
        stamp = self.cfg.data['calibrated_at'].get(mode)
        ctk.CTkLabel(self.top, text=f'Mode: {mode.title()}   (change it on Overview)', text_color=MUTED).pack(anchor='w', padx=22, pady=(18, 2))
        ctk.CTkLabel(self.top, text=f'Last calibrated: {stamp or "not yet"}', text_color=MUTED).pack(anchor='w', padx=22)
        ctk.CTkButton(self.top, text='Recalibrate' if stamp else 'Discover my movements', height=56,
                      font=(FONT_SEMI, 16), state='disabled' if busy else 'normal', command=self.start,
                      **(DISABLED if busy else PRIMARY)).pack(fill='x', padx=22, pady=18)

    # ---- guided capture ----------------------------------------------------------
    def start(self):
        if not self.engine.start_calibration(self.mode()):
            return
        self.results = self.proposal = None
        self.clear(self.result_box)
        self.render_top(busy=True)
        box = ctk.CTkFrame(self.capture_box, **CARD_STYLE)
        box.pack(fill='x', pady=8)
        self.step_label = ctk.CTkLabel(box, text='', text_color=MUTED)
        self.step_label.pack(pady=(18, 0))
        self.prompt_label = ctk.CTkLabel(box, text='', font=(FONT_SEMI, 30), text_color=TEXT, wraplength=620)
        self.prompt_label.pack(pady=(6, 0))
        self.guide_label = ctk.CTkLabel(box, text='', width=180, height=120,
                                        fg_color=CARD, corner_radius=12)
        self.guide_label.pack(pady=(2, 4))
        self.count_label = ctk.CTkLabel(box, text='', font=(FONT_SEMI, 24), text_color=AMBER)
        self.count_label.pack(pady=4)
        self.live_bar = ctk.CTkProgressBar(box, width=440, height=18, progress_color=TEAL, **PROGRESS)
        self.live_bar.set(0)
        self.live_bar.pack(pady=8)
        row = ctk.CTkFrame(box, fg_color='transparent')
        row.pack(pady=(8, 20))
        ctk.CTkButton(row, text='Skip', font=(FONT_SEMI, 17), command=self.engine.skip_calibration_step, **SECONDARY, **BIG_BUTTON).pack(side='left', padx=12)
        ctk.CTkButton(row, text='Cancel', font=(FONT_SEMI, 17), command=self.cancel, **DANGER, **BIG_BUTTON).pack(side='left', padx=12)
        self.app.make_accessible()
        self.poll()

    def cancel(self):
        self.engine.cancel_calibration()
        self.clear(self.capture_box)
        self.render_top()
        self.render_results()

    def poll(self):
        self.job = None
        if not self.alive:
            return
        progress = self.engine.calibration_progress()
        if progress is None:
            self.clear(self.capture_box)
            self.render_top()
            self.render_results()
            return
        if progress['done']:
            self.results = self.engine.finish_calibration()
            self.results_mode = self.mode()
            self.proposal = propose_bindings(self.results, ACTIONS)
            self.clear(self.capture_box)
            self.render_top()
            self.render_results()
            return
        lead = progress['phase'] == 'lead'
        self.step_label.configure(text=f'Step {progress["index"] + 1} of {progress["total"]}' + ('   \u2022   Get ready\u2026' if lead else ''))
        self.prompt_label.configure(text=progress['prompt'])
        gesture = progress.get('gesture')
        guide = None
        if gesture:
            try:
                guide = self.app.gesture_coach.load_image(self.mode(), gesture, (180, 120))
            except Exception:
                guide = None
        if guide is not None:
            self.guide_label.configure(image=guide, text='')
        else:
            self.guide_label.configure(image=None, text='')
        self.count_label.configure(text=f'{int(progress["seconds_left"]) + 1}' if lead else f'{progress["seconds_left"]:.0f} s')
        self.live_bar.set(min(1., max(0., progress['live'])))
        self.job = self.app.after(100, self.poll)

    # ---- body map and suggested controls -------------------------------------------
    def saved_rows(self):
        entries = self.cfg.data['calibration'][self.mode()]
        return [(g, e['status'], max(0., e['max'] - e['rest']), e.get('crosstalk', []))
                for g, e in entries.items() if not e.get('adapted')]

    def render_results(self):
        self.clear(self.result_box)
        fresh = self.results is not None and self.results_mode == self.mode()
        if fresh:
            rows = [(g, r['status'], r['range'], r['crosstalk_with']) for g, r in self.results.items()]
        else:
            rows = self.saved_rows()
        if rows:
            self.body_map(rows)
        self.custom_section()
        if fresh:
            self.suggestions()

    def body_map(self, rows):
        box = ctk.CTkFrame(self.result_box, **CARD_STYLE)
        box.pack(fill='x', pady=8)
        ctk.CTkLabel(box, text='Your body map', font=(FONT_SEMI, 18), text_color=TEXT).pack(anchor='w', padx=22, pady=(18, 2))
        ctk.CTkLabel(box, text='Longer bars are movements you can make more clearly.', text_color=MUTED).pack(anchor='w', padx=22, pady=(0, 10))
        for gesture, status, span, others in rows:
            line = ctk.CTkFrame(box, fg_color='transparent')
            line.pack(fill='x', padx=22, pady=4)
            try:
                guide = self.app.gesture_coach.load_image(self.mode(), gesture, (80, 60))
            except Exception:
                guide = None
            if guide is not None:
                ctk.CTkLabel(line, text='', image=guide, width=80, height=60,
                             fg_color=CARD, corner_radius=8).pack(side='left', padx=(0, 10))
            ctk.CTkLabel(line, text=friendly_name(gesture), width=190, anchor='w', text_color=TEXT).pack(side='left')
            bar = ctk.CTkProgressBar(line, width=300, height=12, progress_color=STATUS_COLORS[status], **PROGRESS)
            bar.set(min(1., max(0., span)))
            bar.pack(side='left', padx=10)
            ctk.CTkLabel(line, text=STATUS_LABELS[status], text_color=STATUS_COLORS[status], font=(FONT_SEMI, 14), width=120, anchor='w').pack(side='left')
            if others:
                names = ', '.join(friendly_name(o) for o in others)
                warning = f'Possible overlap with {names}. Try making this movement more clearly and keep other movements relaxed.'
                ctk.CTkLabel(box, text=warning, text_color=USABLE,
                             font=(FONT, 13), wraplength=640, justify='left').pack(anchor='w', padx=22, pady=2)
        ctk.CTkFrame(box, fg_color='transparent', width=1, height=12).pack()
    
    def suggestions(self):
        box = ctk.CTkFrame(self.result_box, **CARD_STYLE)
        box.pack(fill='x', pady=8)
        ctk.CTkLabel(box, text='Your suggested controls', font=(FONT_SEMI, 18), text_color=TEXT).pack(anchor='w', padx=22, pady=(18, 10))
        assigned = [(a, g) for g, a in self.proposal['bindings'].items() if a != 'disabled']
        for action, gesture in sorted(assigned, key=lambda pair: ACTIONS.index(pair[0])):
            line = ctk.CTkFrame(box, fg_color='transparent')
            line.pack(fill='x', padx=22, pady=3)
            ctk.CTkLabel(line, text=action_label(action), width=220, anchor='w', text_color=TEXT).pack(side='left')
            ctk.CTkLabel(line, text=f'\u2192  {friendly_name(gesture)}', text_color=TEAL, font=(FONT_SEMI, 14), anchor='w').pack(side='left')
        if self.proposal['note']:
            ctk.CTkLabel(box, text=self.proposal['note'], text_color=USABLE, wraplength=640, justify='left').pack(anchor='w', padx=22, pady=(10, 0))
        self.dwell_var = tk.BooleanVar(value=self.proposal['dwell_recommended'])
        if self.proposal['dwell_recommended']:
            ctk.CTkSwitch(box, text='Also turn on dwell clicking', variable=self.dwell_var, **SWITCH).pack(anchor='w', padx=22, pady=12)
        row = ctk.CTkFrame(box, fg_color='transparent')
        row.pack(pady=(10, 20))
        ctk.CTkButton(row, text='Apply these controls', font=(FONT_SEMI, 16), command=self.apply_controls,
                      width=220, height=56, **PRIMARY).pack(side='left', padx=12)
        ctk.CTkButton(row, text='Keep my current controls', font=(FONT_SEMI, 16), command=self.keep_controls,
                      width=240, height=56, **SECONDARY).pack(side='left', padx=12)

    def apply_controls(self):
        self.engine.apply_calibration(self.results_mode, self.results, self.proposal['bindings'])
        if self.proposal['dwell_recommended'] and self.dwell_var.get():
            self.engine.set_dwell(True)
        self.finish_review('Controls saved. Activate MOVA again from Overview to use them.')

    def keep_controls(self):
        self.engine.apply_calibration(self.results_mode, self.results)
        self.finish_review('Your movement ranges were saved. Your controls are unchanged.')

    def finish_review(self, message):
        self.results = self.proposal = None
        self.render_top()
        self.render_results()
        self.app.notify(message)

    # ---- taught gestures -----------------------------------------------------------
    def taught(self):
        return list(self.cfg.data['custom_gestures'][self.mode()])

    def custom_section(self):
        names = self.taught()
        if not names:
            return
        box = ctk.CTkFrame(self.result_box, **CARD_STYLE)
        box.pack(fill='x', pady=8)
        ctk.CTkLabel(box, text='Your taught gestures', font=(FONT_SEMI, 18), text_color=TEXT).pack(anchor='w', padx=22, pady=(18, 10))
        for name in names:
            line = ctk.CTkFrame(box, fg_color='transparent')
            line.pack(fill='x', padx=22, pady=4)
            ctk.CTkLabel(line, text='\u2605 ' + name, width=190, anchor='w', text_color=TEXT).pack(side='left')
            bar = ctk.CTkProgressBar(line, width=300, height=12, progress_color=STRONG, **PROGRESS)
            bar.set(1)
            bar.pack(side='left', padx=10)
            ctk.CTkLabel(line, text='Taught by you', text_color=STRONG, font=(FONT_SEMI, 14), width=120, anchor='w').pack(side='left')
        ctk.CTkLabel(box, text='').pack(pady=4)

    def render_teach(self):
        self.clear(self.teach_box)
        self.live_bars = {}
        # A fresh variable per rebuild: destroyed entries keep a trace on the variable they were given,
        # and that stale callback would fire on every later set().
        self.name_var = tk.StringVar(value=self.name_var.get())
        box = ctk.CTkFrame(self.teach_box, **CARD_STYLE)
        box.pack(fill='x', pady=8)
        ctk.CTkLabel(box, text='Teach MOVA your own gesture', font=(FONT_SEMI, 18), text_color=TEXT).pack(anchor='w', padx=22, pady=(18, 2))
        ctk.CTkLabel(box, text='Choose a movement you can repeat comfortably. Keep your face or hand visible, make the same movement each time, and return to a relaxed position between tries.',
                     text_color=MUTED, wraplength=640, justify='left').pack(anchor='w', padx=22, pady=(0, 12))
        ctk.CTkLabel(box, text='Gesture name', text_color=TEXT, font=(FONT_SEMI, 14)).pack(anchor='w', padx=22, pady=(0, 4))
        row = ctk.CTkFrame(box, fg_color='transparent')
        row.pack(anchor='w', padx=22)
        ctk.CTkEntry(row, textvariable=self.name_var, placeholder_text='Name, for example Wink', width=280, height=56, **ENTRY).pack(side='left')
        ctk.CTkButton(row, text='Record', font=(FONT_SEMI, 16),
                      command=self.start_record, **PRIMARY, **BIG_BUTTON).pack(side='left', padx=12)
        self.record_area = ctk.CTkFrame(box, fg_color='transparent', width=0, height=1)
        self.record_area.pack(fill='x')
        self.note_label = ctk.CTkLabel(box, text=self.note, text_color=USABLE, wraplength=640, justify='left')
        self.note_label.pack(anchor='w', padx=22, pady=(10, 0))
        names = self.taught()
        for name in names:
            line = ctk.CTkFrame(box, fg_color='transparent')
            line.pack(fill='x', padx=22, pady=4)
            ctk.CTkLabel(line, text='\u2605 ' + name, width=190, anchor='w', text_color=TEXT).pack(side='left')
            bar = ctk.CTkProgressBar(line, width=260, height=12, progress_color=TEAL, **PROGRESS)
            bar.set(0)
            bar.pack(side='left', padx=10)
            self.live_bars[name] = bar
            ctk.CTkButton(line, text='Delete', font=(FONT_SEMI, 14), width=140, height=50,
                          command=lambda n=name: self.delete_taught(n), **DANGER).pack(side='left', padx=12)
        ctk.CTkLabel(box, text='Bind a taught gesture to an action on the Gestures page (look for the star).' if names else '',
                     text_color=MUTED).pack(anchor='w', padx=22, pady=(8, 18))
        self.app.make_accessible()

    def set_note(self, text):
        self.note = text
        if self.alive and self.note_label.winfo_exists():
            self.note_label.configure(text=text)

    def start_record(self):
        try:
            self.begin_record()
        except Exception:
            self.fail_record('start_record')

    def begin_record(self):
        started, message = self.engine.start_recording(self.name_var.get().strip())
        if not started:
            self.set_note(message)
            return
        self.set_note('')
        self.recording_name = self.name_var.get().strip()
        self.render_top(busy=True)
        self.clear(self.record_area)
        box = ctk.CTkFrame(self.record_area, fg_color=BG, corner_radius=14, border_width=1, border_color=BORDER)
        box.pack(fill='x', padx=22, pady=14)
        self.rec_prompt = ctk.CTkLabel(box, text='', font=(FONT_SEMI, 26), text_color=TEXT, wraplength=560)
        self.rec_prompt.pack(pady=(16, 0))
        self.rec_count = ctk.CTkLabel(box, text='', font=(FONT_SEMI, 40), text_color=AMBER)
        self.rec_count.pack()
        self.rec_seen = ctk.CTkLabel(box, text='', font=(FONT_SEMI, 16), text_color=STRONG)
        self.rec_seen.pack()
        self.rec_bar = ctk.CTkProgressBar(box, width=420, height=18, progress_color=TEAL, **PROGRESS)
        self.rec_bar.set(0)
        self.rec_bar.pack(pady=8)
        ctk.CTkButton(box, text='Cancel', font=(FONT_SEMI, 17),
                      command=self.cancel_record, **DANGER, **BIG_BUTTON).pack(pady=(4, 16))
        self.app.make_accessible()
        self.poll_record()

    def fail_record(self, where):
        """Any failure in the recording flow: log it, restore the engine, tell the user kindly. Never exits."""
        import traceback
        traceback.print_exc()
        print(f'[MOVA record] recording flow failed in {where}; the app keeps running', flush=True)
        try:
            self.engine.cancel_recording()
            self.engine.take_recording_error()
            self.end_record()
            self.set_note('Something went wrong with that recording \u2014 nothing was changed. Please try again.')
        except Exception:
            traceback.print_exc()

    def cancel_record(self):
        self.engine.cancel_recording()
        self.end_record()

    def end_record(self):
        self.clear(self.record_area)
        self.render_top()

    def poll_record(self):
        self.record_job = None
        if not self.alive:
            return
        try:
            self.step_record()
        except Exception:
            self.fail_record('poll_record')

    def step_record(self):
        progress = self.engine.recording_progress()
        if progress is None:
            problem = self.engine.take_recording_error()
            self.end_record()
            if problem:
                self.set_note(problem)
            return
        if progress['done']:
            self.finish_record()
            return
        lead = progress['phase'] == 'lead'
        self.rec_prompt.configure(text=progress['prompt'])
        self.rec_count.configure(text=str(progress['count']) if lead else 'Now')
        self.rec_bar.set(0 if lead else progress['live'])
        seen = progress.get('visible')
        if seen is None:
            self.rec_seen.configure(text='')
        elif seen:
            self.rec_seen.configure(text='✓ I can see you', text_color=STRONG)
        else:
            self.rec_seen.configure(text='Move into camera view', text_color=USABLE)
        self.record_job = self.app.after(100, self.poll_record)

    def finish_record(self):
        name = self.recording_name
        result = self.engine.finish_recording()
        if result is None:
            self.end_record()
            return
        if result.redo:
            # Only the phase that lacked frames is repeated; keep the recording screen and keep polling.
            self.set_note(result.message)
            self.record_job = self.app.after(100, self.poll_record)
            return
        self.end_record()
        if not result.ok:
            suffix = '' if result.reason == 'error' else ' Press Record to try again.'
            self.set_note(result.message + suffix)
            return
        if not self.engine.save_custom_gesture(name, result.gesture):
            self.set_note(RECORDING_ERROR)
            return
        # Everything below runs on the main thread: refresh the saved list and the results section.
        self.note = f'Saved \u201c{name}\u201d. Bind it to an action on the Gestures page.'
        self.name_var.set('')
        self.render_teach()
        self.render_results()

    def delete_taught(self, name):
        was_bound = self.engine.delete_custom_gesture(name)
        self.note = f'\u201c{name}\u201d was deleted.' + (' Its control was set to none.' if was_bound else '')
        self.render_teach()
        self.render_results()

    def poll_live(self):
        self.live_job = None
        if not self.alive:
            return
        live = self.engine.live_custom_scores()
        for name, bar in self.live_bars.items():
            if bar.winfo_exists():
                bar.set(min(1., max(0., live.get(name, 0.))))
        self.live_job = self.app.after(150, self.poll_live)


class Toast(ctk.CTkToplevel):
    """Small always-on-top window for MOVA Notices. Separate from the Monitor, never takes focus."""
    WIDTH = 440

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.shown = None
        self.styled = False
        self.overrideredirect(True)
        self.attributes('-topmost', True)
        self.configure(fg_color=BG)
        self.body = ctk.CTkFrame(self, fg_color=CARD, border_width=2, border_color=AMBER, corner_radius=14)
        self.body.pack(fill='both', expand=True)
        self.withdraw()
        self.after(250, self.refresh)

    def no_focus(self):
        """Windows: stop the toast from activating, so typing in other apps is never interrupted."""
        if self.styled:
            return
        self.styled = True
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(self.winfo_id()) or self.winfo_id()
            style = user32.GetWindowLongW(hwnd, -20)
            user32.SetWindowLongW(hwnd, -20, style | 0x08000000 | 0x00000080)
        except Exception:
            pass

    def refresh(self):
        if not self.winfo_exists():
            return
        suggestion = self.app.engine.snapshot()[0].suggestion
        current = suggestion['id'] if suggestion else None
        if current != self.shown:
            self.shown = current
            if suggestion:
                self.show(suggestion)
            else:
                self.withdraw()
        self.after(150, self.refresh)

    def show(self, suggestion):
        for child in self.body.winfo_children():
            child.destroy()
        ctk.CTkLabel(self.body, text='MOVA NOTICE', font=(FONT_SEMI, 12), text_color=AMBER).pack(padx=20, pady=(16, 0), anchor='w')
        ctk.CTkLabel(self.body, text=suggestion['text'], font=(FONT_SEMI, 19), text_color=TEXT,
                     wraplength=self.WIDTH - 50, justify='left').pack(padx=20, pady=(4, 12), anchor='w')
        if suggestion['buttons']:
            row = ctk.CTkFrame(self.body, fg_color='transparent')
            row.pack(pady=(0, 18))
            for index, choice in enumerate(suggestion['buttons']):
                ctk.CTkButton(row, text=choice, width=170, height=54, font=(FONT_SEMI, 16),
                              command=lambda c=choice, i=suggestion['id']: self.app.engine.respond_to_suggestion(i, c),
                              **(PRIMARY if index == 0 else SECONDARY)).pack(side='left', padx=6)
        else:
            ctk.CTkLabel(self.body, text='').pack(pady=2)
        self.update_idletasks()
        height = self.body.winfo_reqheight() + 4
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        if self.app.monitor.winfo_viewable():
            x, y = 18, max(0, self.app.monitor.winfo_rooty() - height - 12)
        else:
            x, y = screen_w - self.WIDTH - 24, screen_h - height - 80
        self.geometry(f'{self.WIDTH}x{height}+{x}+{y}')
        self.deiconify()
        self.no_focus()
        self.lift()


class Dashboard(ctk.CTk):
    NAV_PAGES = [('Overview','overview'),('Gestures','gestures'),('Ability Map','ability'),('Settings','settings'),
                 ('Gesture Coach','coach'),('Beyond the Cursor','story')]

    def __init__(self, engine, cfg):
        super().__init__()
        # The intro owns the first visible screen.  Hide the root immediately
        # after Tk creates it so the dashboard cannot flash before run_mova
        # creates the intro window.
        self.withdraw()
        self.engine=engine
        self.cfg=cfg
        self.title('MOVA | Accessible Computer Control')
        self.geometry('1000x680')
        self.minsize(850,600)
        # The dashboard is maximized only after the intro calls enter_mova.
        # Maximizing a withdrawn Tk root can remap it and flash it before the
        # intro appears.
        self.configure(fg_color=BG)
        ctk.set_appearance_mode('dark')
        self.protocol('WM_DELETE_WINDOW',self.on_close)
        self.bind('<Escape>',lambda _event: self.engine.pause())
        self.grid_columnconfigure(1,weight=1)
        self.grid_rowconfigure(0,weight=1)
        self.sidebar = ctk.CTkFrame(self,width=232,fg_color=CARD,corner_radius=0)
        self.sidebar.grid(row=0,column=0,sticky='nsw')
        self.sidebar.grid_propagate(False)
        self.sidebar.pack_propagate(False)
        ctk.CTkFrame(self,width=1,fg_color=BORDER,corner_radius=0).grid(row=0,column=0,sticky='nse')
        ctk.CTkLabel(self.sidebar,text='M O V A',font=(FONT_SEMI,26),text_color=TEXT).pack(padx=24,pady=(30,0),anchor='w')
        ctk.CTkFrame(self.sidebar,width=44,height=3,fg_color=RUST,corner_radius=2).pack(padx=26,pady=(6,8),anchor='w')
        ctk.CTkLabel(self.sidebar,text='Move beyond limitations.',text_color=MUTED,font=(FONT,13)).pack(padx=24,pady=(0,32),anchor='w')
        self.nav_items={}
        for text,page in self.NAV_PAGES:
            row=ctk.CTkFrame(self.sidebar,fg_color='transparent')
            row.pack(fill='x',padx=(10,14),pady=3)
            mark=ctk.CTkFrame(row,width=4,height=30,fg_color=CARD,corner_radius=2)
            mark.pack(side='left',padx=(0,6))
            button=ctk.CTkButton(row,text=text,height=48,anchor='w',fg_color='transparent',hover_color=SURFACE,
                                 text_color=MUTED,font=(FONT,15),corner_radius=10,
                                 command=lambda p=page:self.show_page(p))
            button.pack(side='left',fill='x',expand=True)
            self.nav_items[page]=(mark,button)
        ctk.CTkButton(self.sidebar,text='Exit MOVA',height=46,font=(FONT_SEMI,14),command=self.exit,**DANGER).pack(side='bottom',fill='x',padx=18,pady=22)
        self.content=ctk.CTkScrollableFrame(self,fg_color=BG,scrollbar_button_color=SURFACE,
                                            scrollbar_button_hover_color=SURFACE_HOVER)
        self.content.grid(row=0,column=1,sticky='nsew',padx=28,pady=18)
        self.monitor=Monitor(self)
        self.toast=Toast(self)
        self.ability=AbilityMap(self)
        self.gesture_coach=__import__('mova.gesture_coach',fromlist=['GestureCoach']).GestureCoach(self)
        self.segmented_style=SEGMENTED
        self.card_style=CARD_STYLE
        self.primary_style=PRIMARY
        self.secondary_style=SECONDARY
        self.danger_style=DANGER
        self.font=FONT
        self.font_semi=FONT_SEMI
        self.text_color=TEXT
        self.muted_color=MUTED
        self.amber_color=AMBER
        self.strong_color=STRONG
        from .accessibility_overlays import CursorOverlay, BreakReminder
        self.cursor_overlay=CursorOverlay(self)
        self.break_reminder_window=None
        self.break_reminder_job=None
        self.reset_break_reminder()
        self.show_page('overview')
        self.after(120,self.refresh)
        self.after(300,self.accessibility_sweep)

    def _maximize_responsive(self):
        try:
            self.state('zoomed')
        except tk.TclError:
            try:
                self.attributes('-zoomed', True)
            except tk.TclError:
                pass

    # ---- presentation and keyboard helpers (no application logic) --------------------
    def make_accessible(self):
        make_accessible(self, self.scroll_into_view)

    def accessibility_sweep(self):
        """Pages rebuild parts of themselves; keep every new control keyboard-ready."""
        try:
            if not self.winfo_exists():
                return
            self.make_accessible()
            self.after(300,self.accessibility_sweep)
        except Exception:
            pass

    def scroll_into_view(self,widget):
        """Keep the keyboard-focused control visible inside the scrolling page."""
        try:
            if not str(widget).startswith(str(self.content)):
                return
            canvas=self.content._parent_canvas
            total=max(1,self.content.winfo_height())
            top=widget.winfo_rooty()-self.content.winfo_rooty()
            bottom=top+widget.winfo_height()
            view_top=canvas.canvasy(0)
            view_height=canvas.winfo_height()
            if top<view_top:
                canvas.yview_moveto(max(0.,(top-24)/total))
            elif bottom>view_top+view_height:
                canvas.yview_moveto(min(1.,(bottom+24-view_height)/total))
        except Exception:
            pass

    def mark_nav(self,page):
        """Current page: rust marker, raised surface and bold label (not colour alone)."""
        for name,(mark,button) in self.nav_items.items():
            active=name==page
            mark.configure(fg_color=RUST if active else CARD)
            button.configure(fg_color=SURFACE if active else 'transparent',text_color=TEXT if active else MUTED,
                             font=(FONT_SEMI,15) if active else (FONT,15))

    def clear(self):
        for child in self.content.winfo_children(): child.destroy()

    def heading(self,title,sub):
        ctk.CTkLabel(self.content,text=title,font=(FONT_SEMI,28),text_color=TEXT).pack(anchor='w',pady=(6,2))
        ctk.CTkLabel(self.content,text=sub,text_color=MUTED,font=(FONT,14),wraplength=680,justify='left').pack(anchor='w',pady=(0,18))

    def panel(self):
        box=ctk.CTkFrame(self.content,**CARD_STYLE)
        box.pack(fill='x',pady=8)
        return box

    def section(self,parent,title):
        ctk.CTkLabel(parent,text=title,font=(FONT_SEMI,18),text_color=TEXT).pack(anchor='w',padx=22,pady=(18,4))

    def slider_row(self,parent,label,var,low,high,fmt):
        """A labelled slider with its current value written out, so the setting is never colour or position only."""
        row=ctk.CTkFrame(parent,fg_color='transparent')
        row.pack(fill='x',padx=22,pady=(12,0))
        ctk.CTkLabel(row,text=label,font=(FONT,15),text_color=TEXT).pack(side='left')
        value=ctk.CTkLabel(row,text=fmt.format(var.get()),font=(FONT_SEMI,15),text_color=AMBER)
        value.pack(side='right')
        def show_value(*_):
            try:
                if value.winfo_exists():
                    value.configure(text=fmt.format(var.get()))
            except Exception:
                pass
        var.trace_add('write',show_value)
        ctk.CTkSlider(parent,from_=low,to=high,variable=var,height=22,**SLIDER).pack(fill='x',padx=24,pady=(6,8))

    def show_page(self,page):
        self.page=page
        self.ability.leave()
        self.gesture_coach.leave()
        self.clear()
        self.mark_nav(page)
        if page=='overview':self.overview()
        elif page=='gestures':self.gestures()
        elif page=='ability':self.ability.build()
        elif page=='story':self.show_beyond_cursor()
        elif page=='coach':self.gesture_coach.build_library()
        else:self.settings()
        self.make_accessible()

    def show_beyond_cursor(self):
        """Replay the story without starting a second camera or detector."""
        try:
            from .beyond_cursor import BeyondCursorExperience
            self.withdraw()
            BeyondCursorExperience(self, self.restore_after_story)
        except Exception:
            self.restore_after_story()

    def restore_after_story(self):
        self.deiconify()
        self.lift()
        self.show_page('overview')

    def overview(self):
        self.heading('Welcome to MOVA','Your computer. Your way. Choose one independent interaction mode.')
        top=self.panel()
        self.section(top,'Interaction mode')
        self.mode_var=tk.StringVar(value=self.cfg.data['active_mode'])
        ctk.CTkSegmentedButton(top,values=['face','hand'],variable=self.mode_var,
            command=self.change_mode,height=44,font=(FONT_SEMI,15),**SEGMENTED).pack(fill='x',padx=22,pady=(4,12))
        ctk.CTkLabel(top,text='Face: head + expressions     |     Hand: palm + finger gestures',text_color=MUTED).pack(anchor='w',padx=22,pady=(0,18))
        camera=self.panel()
        self.section(camera,'Live camera preview')
        self.preview=ctk.CTkLabel(camera,text='Initializing camera...',width=344,height=256,fg_color=SURFACE,
                                  corner_radius=12,text_color=MUTED)
        self.preview.pack(padx=22,pady=(6,12))
        self.status=ctk.CTkLabel(camera,text='Standby',text_color=MUTED,font=(FONT,14))
        self.status.pack(anchor='w',padx=22,pady=(0,16))
        self.adapt_label=ctk.CTkLabel(camera,text='',text_color=USABLE,font=(FONT_SEMI,14))
        controls=self.panel()
        ctk.CTkButton(controls,text='Start using MOVA',height=54,font=(FONT_SEMI,16),command=self.activate,
                      **PRIMARY).pack(fill='x',padx=22,pady=(22,10))
        ctk.CTkButton(controls,text='Stop external control',height=48,font=(FONT_SEMI,15),command=self.engine.stop,
                      **SECONDARY).pack(fill='x',padx=22,pady=(0,22))

    def change_mode(self,name):
        self.engine.mode(name)

    def gestures(self):
        mode=self.cfg.data['active_mode']
        self.heading('Gesture assignments',f'Configure {mode.title()} Mode independently. Changes are saved only when applied.')
        panel=self.panel()
        ctk.CTkLabel(panel,text='GESTURE',text_color=MUTED,font=(FONT_SEMI,12)).grid(row=0,column=0,sticky='w',padx=22,pady=(16,6))
        ctk.CTkLabel(panel,text='WINDOWS ACTION',text_color=MUTED,font=(FONT_SEMI,12)).grid(row=0,column=1,sticky='w',padx=22,pady=(16,6))
        self.binding_vars={}
        for index,(name,action) in enumerate(self.cfg.data[mode]['bindings'].items(),1):
            ctk.CTkLabel(panel,text=gesture_label(name),font=(FONT,15),text_color=TEXT).grid(row=index,column=0,sticky='w',padx=22,pady=6)
            var=tk.StringVar(value=action)
            self.binding_vars[name]=var
            ctk.CTkOptionMenu(panel,values=ACTIONS,variable=var,width=240,height=40,**OPTION,
                  command=lambda choice,n=name:self.binding_changed(n,choice)).grid(row=index,column=1,padx=22,pady=6,sticky='e')
        # Taught gestures that are not bound yet appear as extra rows (marked with a star) with the same action list.
        row=len(self.cfg.data[mode]['bindings'])+1
        for taught in self.cfg.data['custom_gestures'][mode]:
            name='custom:'+taught
            if name in self.binding_vars: continue
            ctk.CTkLabel(panel,text=gesture_label(name),font=(FONT,15),text_color=TEXT).grid(row=row,column=0,sticky='w',padx=22,pady=6)
            var=tk.StringVar(value='disabled')
            self.binding_vars[name]=var
            ctk.CTkOptionMenu(panel,values=ACTIONS,variable=var,width=240,height=40,**OPTION,
                  command=lambda choice,n=name:self.binding_changed(n,choice)).grid(row=row,column=1,padx=22,pady=6,sticky='e')
            row+=1
        ctk.CTkFrame(panel,fg_color='transparent',width=1,height=10).grid(row=row,column=0)
        panel.grid_columnconfigure(0,weight=1)
        ctk.CTkButton(self.content,text='Apply gesture changes',height=54,font=(FONT_SEMI,16),
                      command=self.apply_bindings,**PRIMARY).pack(fill='x',pady=(16,10))
        ctk.CTkLabel(self.content,text='Pause must remain assigned to at least one gesture for each mode.',text_color=MUTED).pack(anchor='w')
 
    def binding_changed(self,name,choice):
        if choice == 'disabled':
            return
        for other_name,var in self.binding_vars.items():
            if other_name != name and var.get() == choice:
                var.set('disabled')

    def apply_bindings(self):
        mode=self.cfg.data['active_mode']
        bindings={n:v.get() for n,v in self.binding_vars.items()}
        if 'pause' not in bindings.values():
            self.notify('Keep one Pause / Resume gesture to avoid getting stuck.')
            return
        self.engine.stop()
        self.cfg.data[mode]['bindings']=bindings
        self.cfg.save()
        self.notify('Gesture bindings saved. Activate MOVA again from Overview.')

    def settings(self):
        self.heading('Settings','Tune sensitivity and accessibility for comfortable everyday use.')
        self.sensitivity=tk.DoubleVar(value=float(self.cfg.data['sensitivity']))
        self.threshold=tk.DoubleVar(value=float(self.cfg.data['threshold']))
        self.dwell=tk.BooleanVar(value=bool(self.cfg.data['dwell_enabled']))
        self.dwell_seconds=tk.DoubleVar(value=float(self.cfg.data['dwell_seconds']))
        pane=self.panel()
        self.section(pane,'Cursor and gestures')
        for label,var,low,high,fmt in [('Cursor sensitivity',self.sensitivity,.1,4,'{:.2f}\u00d7'),
                                       ('Gesture activation threshold',self.threshold,.15,.95,'{:.0%}')]:
            self.slider_row(pane,label,var,low,high,fmt)
        ctk.CTkFrame(pane,fg_color='transparent',width=1,height=10).pack()
        dwell_pane=self.panel()
        self.section(dwell_pane,'Dwell clicking')
        ctk.CTkSwitch(dwell_pane,text='Enable dwell click',variable=self.dwell,**SWITCH).pack(anchor='w',padx=22,pady=(6,4))
        self.slider_row(dwell_pane,'Dwell selection time (seconds)',self.dwell_seconds,.6,5,'{:.1f} s')
        ctk.CTkFrame(dwell_pane,fg_color='transparent',width=1,height=10).pack()

        self.spotlight=tk.BooleanVar(value=bool(self.cfg.data['spotlight_enabled']))
        self.spotlight_size=tk.IntVar(value=int(self.cfg.data['spotlight_size']))
        self.spotlight_color=tk.StringVar(value=str(self.cfg.data['spotlight_color']))
        self.dwell_feedback=tk.BooleanVar(value=bool(self.cfg.data['dwell_feedback_enabled']))
        self.dwell_indicator_size=tk.IntVar(value=int(self.cfg.data['dwell_indicator_size']))
        self.dwell_indicator_color=tk.StringVar(value=str(self.cfg.data['dwell_indicator_color']))
        comfort=self.panel()
        self.section(comfort,'Comfort & Accessibility')
        ctk.CTkSwitch(comfort,text='Smart Cursor Spotlight',variable=self.spotlight,**SWITCH).pack(anchor='w',padx=22,pady=(6,8))
        self.slider_row(comfort,'Ring size',self.spotlight_size,18,120,'{:.0f} px')
        ctk.CTkLabel(comfort,text='Ring colour',text_color=MUTED).pack(anchor='w',padx=22,pady=(8,4))
        ctk.CTkOptionMenu(comfort,values=['Rust','Amber','Teal','Ivory'],variable=self.spotlight_color,
                          width=220,height=40,**OPTION).pack(anchor='w',padx=22,pady=(0,14))
        ctk.CTkSwitch(comfort,text='Visual Dwell Feedback',variable=self.dwell_feedback,**SWITCH).pack(anchor='w',padx=22,pady=(6,8))
        self.slider_row(comfort,'Indicator size',self.dwell_indicator_size,24,140,'{:.0f} px')
        ctk.CTkLabel(comfort,text='Progress-ring colour',text_color=MUTED).pack(anchor='w',padx=22,pady=(8,4))
        ctk.CTkOptionMenu(comfort,values=['Rust','Amber','Teal','Ivory'],variable=self.dwell_indicator_color,
                          width=220,height=40,**OPTION).pack(anchor='w',padx=22,pady=(0,14))

        self.break_reminders=tk.BooleanVar(value=bool(self.cfg.data['break_reminders_enabled']))
        self.break_interval=tk.StringVar(value=str(self.cfg.data['break_interval_minutes']))
        comfort_reminders=self.panel()
        self.section(comfort_reminders,'Break Reminders')
        ctk.CTkSwitch(comfort_reminders,text='Enable comfort break reminders',variable=self.break_reminders,**SWITCH).pack(anchor='w',padx=22,pady=(6,8))
        ctk.CTkLabel(comfort_reminders,text='Reminder interval',text_color=MUTED).pack(anchor='w',padx=22,pady=(8,4))
        ctk.CTkOptionMenu(comfort_reminders,values=['15','20','30','45','60'],variable=self.break_interval,
                          width=220,height=40,**OPTION).pack(anchor='w',padx=22,pady=(0,16))

        devices=get_camera_devices()
        self.camera_options={}
        if devices:
            for index,name in enumerate(devices):
                label=f'{name} (Camera {index})'
                self.camera_options[label]=index
        else:
            for index in range(5):
                self.camera_options[f'Camera {index}']=index

        current_id=int(self.cfg.data['camera_id'])
        current_label=next((label for label,camera_id in self.camera_options.items()
                            if camera_id==current_id),None)
        if current_label is None:
            current_label=f'Camera {current_id} (not currently detected)'
            self.camera_options[current_label]=current_id
        self.camera_var=tk.StringVar(value=current_label)

        self.mirror=tk.BooleanVar(value=bool(self.cfg.data['mirror']))
        camera_pane=self.panel()
        self.section(camera_pane,'Camera')
        ctk.CTkLabel(camera_pane,text='Webcam',text_color=MUTED).pack(anchor='w',padx=22,pady=(2,4))
        ctk.CTkOptionMenu(camera_pane,values=list(self.camera_options),variable=self.camera_var,
                          width=360,height=40,**OPTION).pack(anchor='w',padx=22,pady=(0,14))
        ctk.CTkSwitch(camera_pane,text='Mirror camera preview',variable=self.mirror,
                      **SWITCH).pack(anchor='w',padx=22,pady=(0,20))
        self.adaptive_var=tk.BooleanVar(value=bool(self.cfg.data['adaptive_enabled']))
        notices_pane=self.panel()
        self.section(notices_pane,'MOVA Notices')
        ctk.CTkSwitch(notices_pane,text='MOVA Notices: offer easier settings when I struggle or tire',variable=self.adaptive_var,
                      **SWITCH).pack(anchor='w',padx=22,pady=(6,20))
        ctk.CTkButton(self.content,text='Save settings',height=54,font=(FONT_SEMI,16),
                      command=self.save_settings,**PRIMARY).pack(fill='x',pady=(16,10))
        ctk.CTkLabel(self.content,text='Camera changes are applied automatically after saving.',text_color=MUTED).pack(anchor='w')

    def save_settings(self):
        self.engine.stop()
        self.cfg.data.update(sensitivity=self.sensitivity.get(),threshold=self.threshold.get(),
                             dwell_enabled=self.dwell.get(),dwell_seconds=self.dwell_seconds.get(),mirror=self.mirror.get(),
                             camera_id=self.camera_options.get(self.camera_var.get(),self.cfg.data['camera_id']),
                             spotlight_enabled=self.spotlight.get(),
                             spotlight_size=int(self.spotlight_size.get()),
                             spotlight_color=self.spotlight_color.get(),
                             dwell_feedback_enabled=self.dwell_feedback.get(),
                             dwell_indicator_size=int(self.dwell_indicator_size.get()),
                             dwell_indicator_color=self.dwell_indicator_color.get(),
                             break_reminders_enabled=self.break_reminders.get(),
                             break_interval_minutes=int(self.break_interval.get()))
        self.cfg.data['adaptive_enabled']=bool(self.adaptive_var.get())
        self.cfg.save()
        self.reset_break_reminder()
        self.notify('Settings saved. The camera preview will update automatically. Start MOVA again to resume computer control.')

    def notify(self,message):
        from tkinter import messagebox
        messagebox.showinfo('MOVA',message,parent=self)

    def activate(self):
        self.engine.enable()
        self.withdraw()
        self.monitor.show()

    def restore(self):
        self.monitor.withdraw()
        self.deiconify()
        self.lift()
        self.show_page('overview')

    def on_close(self):
        if self.engine.enabled:
            self.withdraw()
            self.monitor.show()
        else:
            self.exit()

    def refresh(self):
        state,frame=self.engine.snapshot()
        if self.page=='overview' and self.winfo_viewable():
            self.status.configure(text=f'{state.state}  |  Tracking: {"Yes" if state.tracking else "No"}  |  {state.gesture}'
                                  +(f'  |  {state.error}' if state.error else ''))
            if frame is not None:
                self.image=ctk.CTkImage(light_image=Image.fromarray(frame),dark_image=Image.fromarray(frame),size=(320,240))
                self.preview.configure(image=self.image,text='')
            self.show_adaptation(state)
        self.after(120,self.refresh)

    def show_adaptation(self,state):
        if state.adapting:
            self.adapt_label.configure(text=f'MOVA is adapting: {", ".join(state.adapting)} easier (session)')
            if not self.adapt_label.winfo_manager():
                self.adapt_label.pack(anchor='w',padx=22,pady=(0,15),after=self.status)
        elif self.adapt_label.winfo_manager():
            self.adapt_label.pack_forget()

    def _now_ms(self):
        return int(time.monotonic()*1000)

    def reset_break_reminder(self):
        if self.break_reminder_job is not None:
            try:
                self.after_cancel(self.break_reminder_job)
            except Exception:
                pass
        interval=int(self.cfg.data.get('break_interval_minutes',20))
        self.break_reminder_deadline=time.monotonic()+interval*60
        if bool(self.cfg.data.get('break_reminders_enabled',False)):
            self.break_reminder_job=self.after(1000,self.check_break_reminder)

    def snooze_break_reminder(self):
        if self.break_reminder_job is not None:
            try:
                self.after_cancel(self.break_reminder_job)
            except Exception:
                pass
        self.break_reminder_deadline=time.monotonic()+10*60
        if bool(self.cfg.data.get('break_reminders_enabled',False)):
            self.break_reminder_job=self.after(1000,self.check_break_reminder)

    def check_break_reminder(self):
        self.break_reminder_job=None
        if not self.winfo_exists():
            return
        if not bool(self.cfg.data.get('break_reminders_enabled',False)):
            return
        if time.monotonic()>=self.break_reminder_deadline:
            if self.break_reminder_window is None or not self.break_reminder_window.winfo_exists():
                from .accessibility_overlays import BreakReminder
                self.break_reminder_window=BreakReminder(self)
                self.break_reminder_deadline=time.monotonic()+int(self.cfg.data.get('break_interval_minutes',20))*60
            self.break_reminder_job=self.after(1000,self.check_break_reminder)
        else:
            self.break_reminder_job=self.after(1000,self.check_break_reminder)

    def exit(self):
        if self.break_reminder_job is not None:
            try:
                self.after_cancel(self.break_reminder_job)
            except Exception:
                pass
            self.break_reminder_job=None
        if self.break_reminder_window is not None:
            try:
                self.break_reminder_window.destroy()
            except Exception:
                pass
        if hasattr(self,'cursor_overlay'):
            self.cursor_overlay.close_overlay()
        self.engine.close()
        self.destroy()
