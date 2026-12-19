"""MOVA three tab dashboard and always on top compact monitor."""
import tkinter as tk
import customtkinter as ctk
from PIL import Image
from .config import ACTIONS
from .calibration import friendly_name, propose_bindings
from .custom_gestures import MESSAGES as RECORDING_MESSAGES

RECORDING_ERROR = RECORDING_MESSAGES['error']

BG = '#101916'
CARD = '#1B2923'
ACCENT = '#B5F5CB'
TEXT = '#F2F8F4'
MUTED = '#A0B7AB'
BORDER = '#35483D'
STRONG = '#5ED68A'
USABLE = '#F2B84B'
QUIET = '#6B7C72'
ACTION_LABELS = {'switch_apps': 'Switch apps (Alt+Tab)', 'keyboard': 'On-screen keyboard'}
STATUS_LABELS = {'strong': 'Strong', 'weak': 'Needs practice', 'unavailable': 'Not detected'}
STATUS_COLORS = {'strong': STRONG, 'weak': USABLE, 'unavailable': QUIET}
# Large targets so every control is easy to hit with a head cursor or dwell click.
BIG_BUTTON = {'width': 170, 'height': 56}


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
        ctk.CTkLabel(self, text='mova.   •   LIVE MONITOR', font=('Segoe UI',17,'bold'), text_color=ACCENT).grid(row=0,column=0,pady=(10,2))
        self.state_label = ctk.CTkLabel(self, text='Standby',text_color=MUTED)
        self.state_label.grid(row=1,column=0)
        self.gesture = ctk.CTkLabel(self, text='Waiting for gesture',font=('Segoe UI',14,'bold'))
        self.gesture.grid(row=2,column=0)
        self.bar = ctk.CTkProgressBar(self, width=264,progress_color=ACCENT)
        self.bar.set(0); self.bar.grid(row=3,column=0,pady=5)
        self.action = ctk.CTkLabel(self, text='Last action: None', text_color=MUTED)
        self.action.grid(row=4,column=0)
        buttons = ctk.CTkFrame(self,fg_color='transparent')
        buttons.grid(row=5,column=0,pady=7)
        ctk.CTkButton(buttons,text='Pause / Resume',width=130,fg_color=CARD,command=app.engine.toggle_pause).pack(side='left',padx=4)
        ctk.CTkButton(buttons,text='Dashboard',width=105,fg_color=ACCENT,text_color=BG,command=app.restore).pack(side='left',padx=4)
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
        ctk.CTkLabel(self.top, text=f'Mode: {mode.title()}   (change it on Overview)', text_color=MUTED).pack(anchor='w', padx=20, pady=(16, 2))
        ctk.CTkLabel(self.top, text=f'Last calibrated: {stamp or "not yet"}', text_color=MUTED).pack(anchor='w', padx=20)
        ctk.CTkButton(self.top, text='Recalibrate' if stamp else 'Discover my movements', height=56,
                      font=('Segoe UI', 16, 'bold'), fg_color=ACCENT, text_color=BG, hover_color='#8cc9a2',
                      state='disabled' if busy else 'normal', command=self.start).pack(fill='x', padx=20, pady=16)

    # ---- guided capture ----------------------------------------------------------
    def start(self):
        if not self.engine.start_calibration(self.mode()):
            return
        self.results = self.proposal = None
        self.clear(self.result_box)
        self.render_top(busy=True)
        box = ctk.CTkFrame(self.capture_box, fg_color=CARD, corner_radius=15)
        box.pack(fill='x', pady=8)
        self.step_label = ctk.CTkLabel(box, text='', text_color=MUTED)
        self.step_label.pack(pady=(16, 0))
        self.prompt_label = ctk.CTkLabel(box, text='', font=('Segoe UI', 32, 'bold'), text_color=TEXT, wraplength=620)
        self.prompt_label.pack(pady=(6, 0))
        self.count_label = ctk.CTkLabel(box, text='', font=('Segoe UI', 22), text_color=ACCENT)
        self.count_label.pack(pady=4)
        self.live_bar = ctk.CTkProgressBar(box, width=440, height=18, progress_color=ACCENT)
        self.live_bar.set(0)
        self.live_bar.pack(pady=8)
        row = ctk.CTkFrame(box, fg_color='transparent')
        row.pack(pady=(8, 18))
        ctk.CTkButton(row, text='Skip', font=('Segoe UI', 17, 'bold'), fg_color=BORDER, command=self.engine.skip_calibration_step, **BIG_BUTTON).pack(side='left', padx=10)
        ctk.CTkButton(row, text='Cancel', font=('Segoe UI', 17, 'bold'), fg_color='#54312F', hover_color='#70403B', command=self.cancel, **BIG_BUTTON).pack(side='left', padx=10)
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
        box = ctk.CTkFrame(self.result_box, fg_color=CARD, corner_radius=15)
        box.pack(fill='x', pady=8)
        ctk.CTkLabel(box, text='Your body map', font=('Segoe UI', 19, 'bold')).pack(anchor='w', padx=20, pady=(16, 2))
        ctk.CTkLabel(box, text='Longer bars are movements you can make more clearly.', text_color=MUTED).pack(anchor='w', padx=20, pady=(0, 8))
        for gesture, status, span, others in rows:
            line = ctk.CTkFrame(box, fg_color='transparent')
            line.pack(fill='x', padx=20, pady=3)
            ctk.CTkLabel(line, text=friendly_name(gesture), width=190, anchor='w').pack(side='left')
            bar = ctk.CTkProgressBar(line, width=300, progress_color=STATUS_COLORS[status])
            bar.set(min(1., max(0., span)))
            bar.pack(side='left', padx=10)
            ctk.CTkLabel(line, text=STATUS_LABELS[status], text_color=STATUS_COLORS[status], width=90, anchor='w').pack(side='left')
            if others:
                names = ', '.join(friendly_name(o) for o in others)
                warning = f'Possible overlap with {names}. Try making this movement more clearly and keep other movements relaxed.'
                ctk.CTkLabel(box, text=warning, text_color=USABLE,
                             font=('Segoe UI', 12), wraplength=640, justify='left').pack(anchor='w', padx=20, pady=2)
    
    def suggestions(self):
        box = ctk.CTkFrame(self.result_box, fg_color=CARD, corner_radius=15)
        box.pack(fill='x', pady=8)
        ctk.CTkLabel(box, text='Your suggested controls', font=('Segoe UI', 19, 'bold')).pack(anchor='w', padx=20, pady=(16, 8))
        assigned = [(a, g) for g, a in self.proposal['bindings'].items() if a != 'disabled']
        for action, gesture in sorted(assigned, key=lambda pair: ACTIONS.index(pair[0])):
            line = ctk.CTkFrame(box, fg_color='transparent')
            line.pack(fill='x', padx=20, pady=2)
            ctk.CTkLabel(line, text=action_label(action), width=220, anchor='w').pack(side='left')
            ctk.CTkLabel(line, text=f'\u2192  {friendly_name(gesture)}', text_color=ACCENT, anchor='w').pack(side='left')
        if self.proposal['note']:
            ctk.CTkLabel(box, text=self.proposal['note'], text_color=USABLE, wraplength=640, justify='left').pack(anchor='w', padx=20, pady=(10, 0))
        self.dwell_var = tk.BooleanVar(value=self.proposal['dwell_recommended'])
        if self.proposal['dwell_recommended']:
            ctk.CTkSwitch(box, text='Also turn on dwell clicking', variable=self.dwell_var, progress_color=ACCENT).pack(anchor='w', padx=20, pady=10)
        row = ctk.CTkFrame(box, fg_color='transparent')
        row.pack(pady=(10, 18))
        ctk.CTkButton(row, text='Apply these controls', font=('Segoe UI', 16, 'bold'), fg_color=ACCENT, text_color=BG,
                      hover_color='#8cc9a2', command=self.apply_controls, width=220, height=56).pack(side='left', padx=10)
        ctk.CTkButton(row, text='Keep my current controls', font=('Segoe UI', 16, 'bold'), fg_color=BORDER,
                      command=self.keep_controls, width=240, height=56).pack(side='left', padx=10)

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
        box = ctk.CTkFrame(self.result_box, fg_color=CARD, corner_radius=15)
        box.pack(fill='x', pady=8)
        ctk.CTkLabel(box, text='Your taught gestures', font=('Segoe UI', 19, 'bold')).pack(anchor='w', padx=20, pady=(16, 8))
        for name in names:
            line = ctk.CTkFrame(box, fg_color='transparent')
            line.pack(fill='x', padx=20, pady=3)
            ctk.CTkLabel(line, text='\u2605 ' + name, width=190, anchor='w').pack(side='left')
            bar = ctk.CTkProgressBar(line, width=300, progress_color=STRONG)
            bar.set(1)
            bar.pack(side='left', padx=10)
            ctk.CTkLabel(line, text='Taught by you', text_color=STRONG, width=110, anchor='w').pack(side='left')
        ctk.CTkLabel(box, text='').pack(pady=4)

    def render_teach(self):
        self.clear(self.teach_box)
        self.live_bars = {}
        # A fresh variable per rebuild: destroyed entries keep a trace on the variable they were given,
        # and that stale callback would fire on every later set().
        self.name_var = tk.StringVar(value=self.name_var.get())
        box = ctk.CTkFrame(self.teach_box, fg_color=CARD, corner_radius=15)
        box.pack(fill='x', pady=8)
        ctk.CTkLabel(box, text='Teach MOVA your own gesture', font=('Segoe UI', 19, 'bold')).pack(anchor='w', padx=20, pady=(16, 2))
        ctk.CTkLabel(box, text='Choose a movement you can repeat comfortably. Keep your face or hand visible, make the same movement each time, and return to a relaxed position between tries.', text_color=MUTED).pack(anchor='w', padx=20, pady=(0, 10))
        row = ctk.CTkFrame(box, fg_color='transparent')
        row.pack(anchor='w', padx=20)
        ctk.CTkEntry(row, textvariable=self.name_var, placeholder_text='Name, for example Wink', width=280, height=56).pack(side='left')
        ctk.CTkButton(row, text='Record', font=('Segoe UI', 16, 'bold'), fg_color=ACCENT, text_color=BG, hover_color='#8cc9a2',
                      command=self.start_record, **BIG_BUTTON).pack(side='left', padx=12)
        self.record_area = ctk.CTkFrame(box, fg_color='transparent', width=0, height=1)
        self.record_area.pack(fill='x')
        self.note_label = ctk.CTkLabel(box, text=self.note, text_color=USABLE, wraplength=640, justify='left')
        self.note_label.pack(anchor='w', padx=20, pady=(10, 0))
        names = self.taught()
        for name in names:
            line = ctk.CTkFrame(box, fg_color='transparent')
            line.pack(fill='x', padx=20, pady=4)
            ctk.CTkLabel(line, text='\u2605 ' + name, width=190, anchor='w').pack(side='left')
            bar = ctk.CTkProgressBar(line, width=260, progress_color=ACCENT)
            bar.set(0)
            bar.pack(side='left', padx=10)
            self.live_bars[name] = bar
            ctk.CTkButton(line, text='Delete', fg_color='#54312F', hover_color='#70403B', width=140, height=50,
                          command=lambda n=name: self.delete_taught(n)).pack(side='left', padx=10)
        ctk.CTkLabel(box, text='Bind a taught gesture to an action on the Gestures page (look for the star).' if names else '',
                     text_color=MUTED).pack(anchor='w', padx=20, pady=(8, 16))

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
        box = ctk.CTkFrame(self.record_area, fg_color=BG, corner_radius=12)
        box.pack(fill='x', padx=20, pady=12)
        self.rec_prompt = ctk.CTkLabel(box, text='', font=('Segoe UI', 26, 'bold'), text_color=TEXT, wraplength=560)
        self.rec_prompt.pack(pady=(14, 0))
        self.rec_count = ctk.CTkLabel(box, text='', font=('Segoe UI', 40, 'bold'), text_color=ACCENT)
        self.rec_count.pack()
        self.rec_seen = ctk.CTkLabel(box, text='', font=('Segoe UI', 16, 'bold'), text_color=STRONG)
        self.rec_seen.pack()
        self.rec_bar = ctk.CTkProgressBar(box, width=420, height=18, progress_color=ACCENT)
        self.rec_bar.set(0)
        self.rec_bar.pack(pady=8)
        ctk.CTkButton(box, text='Cancel', font=('Segoe UI', 17, 'bold'), fg_color='#54312F', hover_color='#70403B',
                      command=self.cancel_record, **BIG_BUTTON).pack(pady=(4, 14))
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
        self.body = ctk.CTkFrame(self, fg_color=CARD, border_width=2, border_color=ACCENT, corner_radius=14)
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
        ctk.CTkLabel(self.body, text=suggestion['text'], font=('Segoe UI', 19, 'bold'), text_color=TEXT,
                     wraplength=self.WIDTH - 50, justify='left').pack(padx=20, pady=(18, 10), anchor='w')
        if suggestion['buttons']:
            row = ctk.CTkFrame(self.body, fg_color='transparent')
            row.pack(pady=(0, 16))
            for index, choice in enumerate(suggestion['buttons']):
                ctk.CTkButton(row, text=choice, width=170, height=54, font=('Segoe UI', 16, 'bold'),
                              fg_color=ACCENT if index == 0 else BORDER, text_color=BG if index == 0 else TEXT,
                              hover_color='#8cc9a2' if index == 0 else '#46604f',
                              command=lambda c=choice, i=suggestion['id']: self.app.engine.respond_to_suggestion(i, c)).pack(side='left', padx=6)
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
    def __init__(self, engine, cfg):
        super().__init__()
        self.engine=engine
        self.cfg=cfg
        self.title('MOVA | Accessible Computer Control')
        self.geometry('1000x680')
        self.minsize(850,600)
        self.configure(fg_color=BG)
        ctk.set_appearance_mode('dark')
        self.protocol('WM_DELETE_WINDOW',self.on_close)
        self.bind('<Escape>',lambda _event: self.engine.pause())
        self.grid_columnconfigure(1,weight=1)
        self.grid_rowconfigure(0,weight=1)
        self.sidebar = ctk.CTkFrame(self,width=218,fg_color=CARD,corner_radius=0)
        self.sidebar.grid(row=0,column=0,sticky='nsw')
        self.sidebar.grid_propagate(False)
        ctk.CTkLabel(self.sidebar,text='mova.',font=('Segoe UI',35,'bold'),text_color=ACCENT).pack(padx=22,pady=(29,0),anchor='w')
        ctk.CTkLabel(self.sidebar,text='Move beyond limitations.',text_color=MUTED).pack(padx=22,pady=(0,40),anchor='w')
        for text,page in [('Overview','overview'),('Gestures','gestures'),('Ability Map','ability'),('Settings','settings')]:
            ctk.CTkButton(self.sidebar,text=text,height=47,anchor='w',fg_color='transparent',hover_color=BORDER,
                          font=('Segoe UI',16),command=lambda p=page:self.show_page(p)).pack(fill='x',padx=12,pady=4)
        ctk.CTkButton(self.sidebar,text='Exit MOVA',fg_color='#54312F',hover_color='#70403B',command=self.exit).pack(side='bottom',fill='x',padx=15,pady=20)
        self.content=ctk.CTkScrollableFrame(self,fg_color=BG)
        self.content.grid(row=0,column=1,sticky='nsew',padx=20,pady=14)
        self.monitor=Monitor(self)
        self.toast=Toast(self)
        self.ability=AbilityMap(self)
        self.show_page('overview')
        self.after(120,self.refresh)

    def clear(self):
        for child in self.content.winfo_children(): child.destroy()

    def heading(self,title,sub):
        ctk.CTkLabel(self.content,text=title,font=('Segoe UI',29,'bold'),text_color=TEXT).pack(anchor='w',pady=(10,0))
        ctk.CTkLabel(self.content,text=sub,text_color=MUTED,font=('Segoe UI',14)).pack(anchor='w',pady=(0,20))

    def panel(self):
        box=ctk.CTkFrame(self.content,fg_color=CARD,corner_radius=15)
        box.pack(fill='x',pady=8)
        return box

    def show_page(self,page):
        self.page=page
        self.ability.leave()
        self.clear()
        if page=='overview':self.overview()
        elif page=='gestures':self.gestures()
        elif page=='ability':self.ability.build()
        else:self.settings()

    def overview(self):
        self.heading('Welcome to MOVA','Your computer. Your way. Choose one independent interaction mode.')
        top=self.panel()
        ctk.CTkLabel(top,text='Interaction mode',font=('Segoe UI',19,'bold')).pack(anchor='w',padx=20,pady=(16,8))
        self.mode_var=tk.StringVar(value=self.cfg.data['active_mode'])
        ctk.CTkSegmentedButton(top,values=['face','hand'],variable=self.mode_var,
            command=self.change_mode,selected_color=ACCENT,selected_hover_color='#8cc9a2',text_color=BG).pack(fill='x',padx=20,pady=(0,18))
        ctk.CTkLabel(top,text='Face: head + expressions     |     Hand: palm + finger gestures',text_color=MUTED).pack(anchor='w',padx=20,pady=(0,16))
        camera=self.panel()
        ctk.CTkLabel(camera,text='Live camera preview',font=('Segoe UI',19,'bold')).pack(anchor='w',padx=20,pady=(14,8))
        self.preview=ctk.CTkLabel(camera,text='Initializing camera...',height=228)
        self.preview.pack(padx=20,pady=(0,12))
        self.status=ctk.CTkLabel(camera,text='Standby',text_color=MUTED)
        self.status.pack(anchor='w',padx=20,pady=(0,15))
        self.adapt_label=ctk.CTkLabel(camera,text='',text_color=USABLE)
        controls=self.panel()
        ctk.CTkButton(controls,text='Start using MOVA',height=49,fg_color=ACCENT,text_color=BG,
                      hover_color='#8cc9a2',font=('Segoe UI',16,'bold'),command=self.activate).pack(fill='x',padx=20,pady=(20,8))
        ctk.CTkButton(controls,text='Stop external control',height=42,fg_color=BORDER,
                      command=self.engine.stop).pack(fill='x',padx=20,pady=(0,20))

    def change_mode(self,name):
        self.engine.mode(name)

    def gestures(self):
        mode=self.cfg.data['active_mode']
        self.heading('Gesture assignments',f'Configure {mode.title()} Mode independently. Changes are saved only when applied.')
        panel=self.panel()
        ctk.CTkLabel(panel,text='Gesture',text_color=MUTED).grid(row=0,column=0,sticky='w',padx=18,pady=12)
        ctk.CTkLabel(panel,text='Windows action',text_color=MUTED).grid(row=0,column=1,sticky='w',padx=18)
        self.binding_vars={}
        for index,(name,action) in enumerate(self.cfg.data[mode]['bindings'].items(),1):
            ctk.CTkLabel(panel,text=gesture_label(name),font=('Segoe UI',14)).grid(row=index,column=0,sticky='w',padx=18,pady=8)
            var=tk.StringVar(value=action)
            self.binding_vars[name]=var
            ctk.CTkOptionMenu(panel,values=ACTIONS,variable=var,width=220,fg_color=BORDER,
                  button_color='#536958',
                  command=lambda choice,n=name:self.binding_changed(n,choice)).grid(row=index,column=1,padx=18,pady=8,sticky='e')
        # Taught gestures that are not bound yet appear as extra rows (marked with a star) with the same action list.
        row=len(self.cfg.data[mode]['bindings'])+1
        for taught in self.cfg.data['custom_gestures'][mode]:
            name='custom:'+taught
            if name in self.binding_vars: continue
            ctk.CTkLabel(panel,text=gesture_label(name),font=('Segoe UI',14)).grid(row=row,column=0,sticky='w',padx=18,pady=8)
            var=tk.StringVar(value='disabled')
            self.binding_vars[name]=var
            ctk.CTkOptionMenu(panel,values=ACTIONS,variable=var,width=220,fg_color=BORDER,
                  button_color='#536958',
                  command=lambda choice,n=name:self.binding_changed(n,choice)).grid(row=row,column=1,padx=18,pady=8,sticky='e')
            row+=1
        panel.grid_columnconfigure(0,weight=1)
        ctk.CTkButton(self.content,text='Apply gesture changes',height=50,fg_color=ACCENT,text_color=BG,
                      command=self.apply_bindings).pack(fill='x',pady=15)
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
        pane=self.panel()
        self.sensitivity=tk.DoubleVar(value=float(self.cfg.data['sensitivity']))
        self.threshold=tk.DoubleVar(value=float(self.cfg.data['threshold']))
        self.dwell=tk.BooleanVar(value=bool(self.cfg.data['dwell_enabled']))
        self.dwell_seconds=tk.DoubleVar(value=float(self.cfg.data['dwell_seconds']))
        for label,var,low,high in [('Cursor sensitivity',self.sensitivity,.1,4),('Gesture activation threshold',self.threshold,.15,.95),
                                   ('Dwell selection time (seconds)',self.dwell_seconds,.6,5)]:
            ctk.CTkLabel(pane,text=label,font=('Segoe UI',15)).pack(anchor='w',padx=20,pady=(14,0))
            ctk.CTkSlider(pane,from_=low,to=high,variable=var).pack(fill='x',padx=22,pady=(3,8))
        ctk.CTkSwitch(pane,text='Enable dwell click',variable=self.dwell,progress_color=ACCENT).pack(anchor='w',padx=20,pady=14)
        ctk.CTkLabel(pane,text='Camera',text_color=MUTED).pack(anchor='w',padx=20)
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
        ctk.CTkSwitch(pane,text='Mirror camera preview',variable=self.mirror,
                      progress_color=ACCENT).pack(anchor='w',padx=20,pady=(0,16))

        ctk.CTkOptionMenu(pane,values=list(self.camera_options),variable=self.camera_var).pack(anchor='w',padx=20,pady=(4,20))
        self.adaptive_var=tk.BooleanVar(value=bool(self.cfg.data['adaptive_enabled']))
        ctk.CTkSwitch(pane,text='MOVA Notices: offer easier settings when I struggle or tire',variable=self.adaptive_var,
                      progress_color=ACCENT).pack(anchor='w',padx=20,pady=(0,20))
        ctk.CTkButton(self.content,text='Save settings',height=49,fg_color=ACCENT,text_color=BG,command=self.save_settings).pack(fill='x',pady=12)
        ctk.CTkLabel(self.content,text='Camera changes are applied automatically after saving.',text_color=MUTED).pack(anchor='w')

    def save_settings(self):
        self.engine.stop()
        self.cfg.data.update(sensitivity=self.sensitivity.get(),threshold=self.threshold.get(),
                             dwell_enabled=self.dwell.get(),dwell_seconds=self.dwell_seconds.get(),mirror=self.mirror.get(),
                             camera_id=self.camera_options.get(self.camera_var.get(),self.cfg.data['camera_id']))
        self.cfg.data['adaptive_enabled']=bool(self.adaptive_var.get())
        self.cfg.save()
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
                self.adapt_label.pack(anchor='w',padx=20,pady=(0,15),after=self.status)
        elif self.adapt_label.winfo_manager():
            self.adapt_label.pack_forget()

    def exit(self):
        self.engine.close()
        self.destroy()
