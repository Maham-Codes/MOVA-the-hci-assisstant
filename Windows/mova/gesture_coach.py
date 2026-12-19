"""Gesture Coach library and practice UI."""

from pathlib import Path

import tkinter as tk
import customtkinter as ctk
from PIL import Image


GESTURES = {
    'hand': (
        ('index_pinch', 'Index Pinch',
         'Bring the tip of your thumb close to your index fingertip.',
         'Keep your palm steady, touch thumb and index fingertips together, then relax.'),
        ('middle_pinch', 'Middle Pinch',
         'Bring the tip of your thumb close to your middle fingertip.',
         'Hold the palm steady and bring thumb and middle fingertips together.'),
        ('ring_pinch', 'Ring Pinch',
         'Bring the tip of your thumb close to your ring fingertip.',
         'Keep the other fingers comfortable and touch thumb and ring fingertips together.'),
        ('pinky_pinch', 'Pinky Pinch',
         'Bring the tip of your thumb close to your pinky fingertip.',
         'Keep the hand visible and touch thumb and pinky fingertips together.'),
        ('open_palm', 'Open Palm',
         'Extend all four fingers away from the palm.',
         'Face the camera with an open hand and keep all four fingertips raised.'),
        ('closed_fist', 'Closed Fist',
         'Fold all four fingers toward the palm.',
         'Make a relaxed fist while keeping the palm visible to the camera.'),
    ),
    'face': (
        ('jawOpen', 'Open Jaw',
         'Open your mouth by lowering your jaw.',
         'Look at the camera and open your mouth gently. Relax between tries.'),
        ('browInnerUp', 'Raise Inner Brows',
         'Raise the inner part of your eyebrows.',
         'Keep looking at the camera and lift only the inner eyebrows gently.'),
        ('mouthPucker', 'Pucker Mouth',
         'Draw your lips together into a small pucker.',
         'Keep your head steady and gently purse your lips as shown.'),
        ('mouthSmileLeft', 'Left Smile',
         'Raise the left side of your mouth.',
         'Smile gently, emphasizing the left side of your mouth if comfortable.'),
        ('mouthSmileRight', 'Right Smile',
         'Raise the right side of your mouth.',
         'Smile gently, emphasizing the right side of your mouth if comfortable.'),
        ('eyeBlinkLeft', 'Blink Left Eye',
         'Close your left eye briefly.',
         'Blink only with the left eye while keeping the right eye open.'),
        ('eyeBlinkRight', 'Blink Right Eye',
         'Close your right eye briefly.',
         'Blink only with the right eye while keeping the left eye open.'),
        ('mouthRollLower', 'Lower Lip Roll',
         'Roll or lower the lower lip.',
         'Keep looking at the camera and lower the lip gently without strain.'),
    ),
}


class GestureCoach:
    def __init__(self, app):
        self.app = app
        self.category = 'hand'
        self.selected = None
        self.practising = False
        self.practice_job = None
        self.image_cache = {}

    def project_root(self):
        return Path(__file__).resolve().parent.parent

    def image_path(self, category, name):
        primary = self.project_root() / 'assets' / 'gesture_coach' / category / f'{name}.png'
        if primary.exists():
            return primary
        fallback = self.project_root() / 'mova' / 'assets' / 'gesture_coach' / category / f'{name}.png'
        return fallback

    def load_image(self, category, name, size):
        key = (category, name, int(size[0]), int(size[1]))
        if key in self.image_cache:
            return self.image_cache[key]
        path = self.image_path(category, name)
        try:
            image = Image.open(path)
            image = image.convert('RGBA')
            original = image.copy()
            original.thumbnail(size, Image.Resampling.LANCZOS)
            canvas = Image.new('RGBA', size, (21, 28, 27, 255))
            canvas.alpha_composite(original, ((size[0] - original.width)//2,
                                              (size[1] - original.height)//2))
            loaded = ctk.CTkImage(light_image=canvas, dark_image=canvas, size=size)
            self.image_cache[key] = loaded
            return loaded
        except Exception:
            return None

    def leave(self):
        self.stop_practice()

    def stop_practice(self):
        self.practising = False
        if self.practice_job is not None:
            try:
                self.app.after_cancel(self.practice_job)
            except Exception:
                pass
            self.practice_job = None

    def clear(self):
        self.app.clear()

    def build_library(self):
        self.stop_practice()
        self.selected = None
        self.app.clear()
        self.app.heading(
            'Gesture Coach',
            'Learn at your own pace. Discover the interactions that work for you.',
        )
        panel = self.app.panel()
        category_label = 'Hand Interactions' if self.category == 'hand' else 'Face Interactions'
        ctk.CTkSegmentedButton(
            panel,
            values=['Hand Interactions', 'Face Interactions'],
            variable=tk.StringVar(value=category_label),
            command=self.change_category,
            height=44,
            **self.app.segmented_style,
        ).pack(fill='x', padx=22, pady=18)

        grid = ctk.CTkFrame(self.app.content, fg_color='transparent')
        grid.pack(fill='both', expand=True)
        grid.grid_columnconfigure((0, 1, 2), weight=1)

        category = self.category
        gestures = GESTURES[category]
        for index, (name, label, short, _instructions) in enumerate(gestures):
            card = ctk.CTkFrame(grid, **self.app.card_style)
            row, column = divmod(index, 3)
            card.grid(row=row, column=column, padx=8, pady=8, sticky='nsew')
            image = self.load_image(category, name, (220, 150))
            ctk.CTkLabel(card, text='', image=image, width=220, height=150,
                         fg_color='#151C1B', corner_radius=10).pack(padx=14, pady=(14, 8))
            ctk.CTkLabel(card, text=label, font=(self.app.font_semi, 17),
                         text_color=self.app.text_color).pack(anchor='w', padx=14)
            ctk.CTkLabel(card, text=short, wraplength=220, justify='left',
                         text_color=self.app.muted_color,
                         font=(self.app.font, 13)).pack(anchor='w', padx=14, pady=(4, 10))
            ctk.CTkButton(
                card, text='Learn / Practise', height=46,
                command=lambda n=name, c=category: self.open_detail(c, n),
                **self.app.primary_style,
            ).pack(fill='x', padx=14, pady=(0, 14))

    def change_category(self, label):
        self.category = 'hand' if label == 'Hand Interactions' else 'face'
        self.build_library()

    def open_detail(self, category, name):
        self.stop_practice()
        self.category = category
        item = next(item for item in GESTURES[category] if item[0] == name)
        _name, label, short, instructions = item
        self.selected = name
        self.app.clear()
        self.app.heading('Gesture Coach', 'Learn at your own pace.')
        card = self.app.panel()
        image = self.load_image(category, name, (420, 290))
        ctk.CTkLabel(card, text='', image=image, width=420, height=290,
                     fg_color='#151C1B', corner_radius=12).pack(padx=22, pady=(22, 12))
        ctk.CTkLabel(card, text=label, font=(self.app.font_semi, 24),
                     text_color=self.app.text_color).pack(anchor='w', padx=22)
        ctk.CTkLabel(card, text=short, wraplength=680, justify='left',
                     text_color=self.app.muted_color,
                     font=(self.app.font, 15)).pack(anchor='w', padx=22, pady=(6, 10))
        ctk.CTkLabel(card, text='How to perform it',
                     font=(self.app.font_semi, 17),
                     text_color=self.app.text_color).pack(anchor='w', padx=22)
        ctk.CTkLabel(card, text=instructions, wraplength=680, justify='left',
                     text_color=self.app.muted_color,
                     font=(self.app.font, 15)).pack(anchor='w', padx=22, pady=(4, 14))
        row = ctk.CTkFrame(card, fg_color='transparent')
        row.pack(fill='x', padx=22, pady=(4, 22))
        ctk.CTkButton(row, text='Start Practice', command=self.start_practice,
                      height=54, **self.app.primary_style).pack(side='left', padx=(0, 10))
        ctk.CTkButton(row, text='Back', command=self.build_library,
                      height=54, **self.app.secondary_style).pack(side='left')

    def effective_threshold(self, name):
        mode = self.app.cfg.data['active_mode']
        entry = self.app.cfg.data['calibration'].get(mode, {}).get(name)
        if isinstance(entry, dict) and entry.get('status') != 'unavailable':
            return float(entry.get('threshold', self.app.cfg.data['threshold']))
        return float(self.app.cfg.data['threshold'])

    def start_practice(self):
        if self.selected is None:
            return
        active_mode = self.app.cfg.data['active_mode']
        if active_mode != self.category:
            self.show_practice_message(
                f'{self.category.title()} practice needs {self.category.title()} Mode. '
                'Change the mode on Overview without switching during practice.'
            )
            return
        self.practising = True
        self.build_practice()

    def build_practice(self):
        self.app.clear()
        item = next(item for item in GESTURES[self.category] if item[0] == self.selected)
        _name, label, short, instructions = item
        self.app.heading('Practice', label)
        card = self.app.panel()
        image = self.load_image(self.category, self.selected, (360, 250))
        ctk.CTkLabel(card, text='', image=image, width=360, height=250,
                     fg_color='#151C1B', corner_radius=12).pack(padx=22, pady=(22, 10))
        ctk.CTkLabel(card, text=instructions, wraplength=680, justify='left',
                     text_color=self.app.muted_color,
                     font=(self.app.font, 15)).pack(anchor='w', padx=22)
        self.feedback = ctk.CTkLabel(card, text='Preparing tracking...',
                                     font=(self.app.font_semi, 18),
                                     text_color=self.app.amber_color)
        self.feedback.pack(anchor='w', padx=22, pady=(14, 8))
        row = ctk.CTkFrame(card, fg_color='transparent')
        row.pack(fill='x', padx=22, pady=(8, 22))
        ctk.CTkButton(row, text='Stop Practice', command=self.stop_practice_view,
                      height=54, **self.app.danger_style).pack(side='left')
        self.poll_practice()

    def show_practice_message(self, message):
        self.app.clear()
        self.app.heading('Practice', message)
        card = self.app.panel()
        ctk.CTkButton(card, text='Back', command=self.build_library,
                      height=54, **self.app.secondary_style).pack(padx=22, pady=22)

    def poll_practice(self):
        self.practice_job = None
        if not self.practising:
            return
        try:
            status, _frame = self.app.engine.snapshot()
            if not status.tracking:
                message = 'Tracking is currently unavailable. Please check your camera and try again.'
                colour = self.app.amber_color
            elif status.mode == self.category and status.gesture == self.selected:
                threshold = self.effective_threshold(self.selected)
                if status.strength >= threshold:
                    message = 'Excellent! MOVA recognized the gesture.'
                    colour = self.app.strong_color
                else:
                    message = 'Not detected yet. Compare your position with the illustration and try again.'
                    colour = self.app.amber_color
            else:
                message = 'Not detected yet. Compare your position with the illustration and try again.'
                colour = self.app.amber_color
            if hasattr(self, 'feedback') and self.feedback.winfo_exists():
                self.feedback.configure(text=message, text_color=colour)
        except Exception:
            if hasattr(self, 'feedback') and self.feedback.winfo_exists():
                self.feedback.configure(
                    text='Tracking is currently unavailable. Please check your camera and try again.',
                    text_color=self.app.amber_color,
                )
        self.practice_job = self.app.after(150, self.poll_practice)

    def stop_practice_view(self):
        self.stop_practice()
        self.open_detail(self.category, self.selected)
