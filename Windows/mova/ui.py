"""MOVA three tab dashboard and always on top compact monitor."""
import tkinter as tk
import customtkinter as ctk
from PIL import Image
from .config import ACTIONS

BG = '#101916'
CARD = '#1B2923'
ACCENT = '#B5F5CB'
TEXT = '#F2F8F4'
MUTED = '#A0B7AB'
BORDER = '#35483D'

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
        for text,page in [('Overview','overview'),('Gestures','gestures'),('Settings','settings')]:
            ctk.CTkButton(self.sidebar,text=text,height=47,anchor='w',fg_color='transparent',hover_color=BORDER,
                          font=('Segoe UI',16),command=lambda p=page:self.show_page(p)).pack(fill='x',padx=12,pady=4)
        ctk.CTkButton(self.sidebar,text='Exit MOVA',fg_color='#54312F',hover_color='#70403B',command=self.exit).pack(side='bottom',fill='x',padx=15,pady=20)
        self.content=ctk.CTkScrollableFrame(self,fg_color=BG)
        self.content.grid(row=0,column=1,sticky='nsew',padx=20,pady=14)
        self.monitor=Monitor(self)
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
        self.clear()
        if page=='overview':self.overview()
        elif page=='gestures':self.gestures()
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
            ctk.CTkLabel(panel,text=name,font=('Segoe UI',14)).grid(row=index,column=0,sticky='w',padx=18,pady=8)
            var=tk.StringVar(value=action)
            self.binding_vars[name]=var
            ctk.CTkOptionMenu(panel,values=ACTIONS,variable=var,width=220,fg_color=BORDER,
                              button_color='#536958').grid(row=index,column=1,padx=18,pady=8,sticky='e')
        panel.grid_columnconfigure(0,weight=1)
        ctk.CTkButton(self.content,text='Apply gesture changes',height=50,fg_color=ACCENT,text_color=BG,
                      command=self.apply_bindings).pack(fill='x',pady=15)
        ctk.CTkLabel(self.content,text='Pause must remain assigned to at least one gesture for each mode.',text_color=MUTED).pack(anchor='w')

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
        ctk.CTkLabel(pane,text='Camera device number',text_color=MUTED).pack(anchor='w',padx=20)
        self.camera_var=tk.StringVar(value=str(self.cfg.data['camera_id']))
        ctk.CTkOptionMenu(pane,values=[str(i) for i in range(5)],variable=self.camera_var).pack(anchor='w',padx=20,pady=(4,20))
        ctk.CTkButton(self.content,text='Save settings',height=49,fg_color=ACCENT,text_color=BG,command=self.save_settings).pack(fill='x',pady=12)
        ctk.CTkLabel(self.content,text='Camera selection changes require restarting MOVA.',text_color=MUTED).pack(anchor='w')

    def save_settings(self):
        self.engine.stop()
        self.cfg.data.update(sensitivity=self.sensitivity.get(),threshold=self.threshold.get(),
                             dwell_enabled=self.dwell.get(),dwell_seconds=self.dwell_seconds.get(),
                             camera_id=int(self.camera_var.get()))
        self.cfg.save()
        self.notify('Settings saved. Reopen MOVA for a different camera.')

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
        self.after(120,self.refresh)

    def exit(self):
        self.engine.close()
        self.destroy()
