"""Native exam sign-in using the Velarora web login's layout and styling."""

from pathlib import Path
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageOps, ImageTk

from workstation.exam_pause import BORDER, MUTED, SURFACE, TEXT


class StudentLogin(tk.Toplevel):
    def __init__(self, parent, submit):
        super().__init__(parent, bg=SURFACE)
        self.withdraw()
        self.title('Velarora — Student sign-in')
        self.attributes('-topmost', True)
        self.protocol('WM_DELETE_WINDOW', lambda: None)
        self.scale = self.winfo_fpixels('1i') / 96
        self.number = tk.StringVar(self)
        self.password = tk.StringVar(self)
        self.status = tk.StringVar(self)
        self._style_controls()
        self.spinner_frames = self._make_spinner()
        self.spinner_job = None
        self.spinner_frame = 0

        self.columnconfigure((0, 1), weight=1, uniform='auth')
        self.rowconfigure(0, weight=1)
        self.form_side = tk.Frame(self, bg=SURFACE)
        self.form_side.grid(row=0, column=0, sticky='nsew')
        self.form = tk.Frame(self.form_side, bg=SURFACE)
        self.form.place(relx=.5, rely=.5, anchor='center')
        self.form.columnconfigure(0, weight=1)

        self._label('Velarora', 20, bold=True).grid(sticky='ew', pady=(0, self._px(22)))
        self._label('Student sign-in', 25, bold=True).grid(sticky='ew', pady=(0, self._px(8)))
        self.description = self._label('Sign in to begin your exam. Screen monitoring starts after you sign in.',
                                       13, color=MUTED)
        self.description.grid(sticky='ew', pady=(0, self._px(24)))
        self.number_entry = self._field('Student number', self.number)
        self.password_entry = self._field('Password', self.password, show='•')
        self.number_entry.bind('<Return>', lambda _event: self.password_entry.focus_set())
        self.password_entry.bind('<Return>', lambda _event: submit())
        self.button = ttk.Button(self.form, text='Sign in to exam', command=submit, style='ExamLogin.TButton')
        self.form.rowconfigure(self.form.grid_size()[1], minsize=self._px(40))
        self.button.grid(sticky='nsew')

        self.status_panel = tk.Frame(self.form, bg=SURFACE)
        self.status_label = tk.Label(self.status_panel, textvariable=self.status,
                                     font=self._font(12), anchor='w', justify='left', bd=0)
        self.status_label.pack(fill='x', padx=self._px(12), pady=self._px(10))

        self.visual = tk.Frame(self, bg='#ededee')
        self.photo_label = tk.Label(self.visual, bd=0, bg='#ededee', highlightthickness=0)
        self.photo_label.place(relwidth=1, relheight=1)
        self.photo = None
        image_path = Path(__file__).resolve().parents[1] / 'frontend' / 'assets' / 'computer-lab2.jpg'
        try:
            with Image.open(image_path) as image:
                self.photo = ImageOps.grayscale(image)
        except OSError:
            pass
        self.photo_job = None
        self.layout_job = None
        self.visual.bind('<Configure>', self._schedule_photo)
        self.bind('<Configure>', self._schedule_layout)
        self.bind('<Map>', self._schedule_layout)

    def _px(self, value):
        return round(value * self.scale)

    def _font(self, size, bold=False):
        return ('Segoe UI', -self._px(size), 'bold' if bold else 'normal')

    def _label(self, text, size, color=TEXT, bold=False):
        return tk.Label(self.form, text=text, bg=SURFACE, fg=color, bd=0, padx=0, pady=0,
                        font=self._font(size, bold), anchor='w', justify='left')

    def _field(self, title, variable, **options):
        self._label(title, 12, color='#44474d').grid(sticky='ew', pady=(0, self._px(8)))
        entry = ttk.Entry(self.form, textvariable=variable, style='ExamLogin.TEntry',
                          font=self._font(14), width=1, **options)
        self.form.rowconfigure(self.form.grid_size()[1], minsize=self._px(62))
        entry.grid(sticky='nsew', pady=(0, self._px(20)))
        return entry

    def _style_controls(self):
        style = ttk.Style(self)
        self._style_images = []

        def frame_image(radius, fill, outline):
            width, height = self._px(40), self._px(42)
            image = Image.new('RGB', (width * 3, height * 3), SURFACE)
            ImageDraw.Draw(image).rounded_rectangle(
                (0, 0, width * 3 - 1, height * 3 - 1), radius=self._px(radius) * 3,
                fill=fill, outline=outline, width=max(self._px(1), 1) * 3,
            )
            photo = ImageTk.PhotoImage(image.resize((width, height), Image.Resampling.LANCZOS), master=self)
            self._style_images.append(photo)
            return photo

        style.element_create('ExamLogin.input', 'image', frame_image(10, SURFACE, '#dedfe2'),
                             ('focus', frame_image(10, SURFACE, '#777777')), border=self._px(13), sticky='nsew')
        style.layout('ExamLogin.TEntry', [('ExamLogin.input', {'sticky': 'nsew', 'children': [
            ('Entry.padding', {'sticky': 'nsew', 'children': [('Entry.textarea', {'sticky': 'nsew'})]})
        ]})])
        style.configure('ExamLogin.TEntry', padding=(self._px(16), 0), foreground=TEXT, fieldbackground=SURFACE)

        style.element_create('ExamLogin.button', 'image', frame_image(8, '#171719', '#171719'),
                             ('disabled', frame_image(8, '#89898b', '#89898b')),
                             ('focus', frame_image(8, '#171719', '#777777')),
                             ('active', frame_image(8, '#303033', '#303033')), border=self._px(11), sticky='nsew')
        style.layout('ExamLogin.TButton', [('ExamLogin.button', {'sticky': 'nsew', 'children': [
            ('Button.padding', {'sticky': 'nsew', 'children': [('Button.label', {'sticky': 'nsew'})]})
        ]})])
        style.configure('ExamLogin.TButton', padding=(self._px(14), 0), foreground=SURFACE,
                        font=self._font(13, True), anchor='center')
        style.map('ExamLogin.TButton', foreground=[('disabled', SURFACE)])

    def _make_spinner(self):
        size = self._px(16)
        frames = []
        for angle in range(0, 360, 30):
            image = Image.new('RGBA', (size * 3, size * 3))
            draw = ImageDraw.Draw(image)
            box = (3, 3, size * 3 - 4, size * 3 - 4)
            draw.ellipse(box, outline='#bbbbbd', width=4)
            draw.arc(box, angle, angle + 110, fill=SURFACE, width=5)
            frames.append(ImageTk.PhotoImage(image.resize((size, size), Image.Resampling.LANCZOS), master=self))
        return frames

    def set_busy(self, busy):
        if busy and self.spinner_job is None:
            self._spin()
        elif not busy and self.spinner_job is not None:
            self.after_cancel(self.spinner_job)
            self.spinner_job = None
            self.button.configure(text='Sign in to exam', image='')

    def _spin(self):
        self.button.configure(text='Signing in…', image=self.spinner_frames[self.spinner_frame], compound='left')
        self.spinner_frame = (self.spinner_frame + 1) % len(self.spinner_frames)
        self.spinner_job = self.after(65, self._spin)

    def _schedule_layout(self, event):
        if event.widget is self and self.layout_job is None:
            self.layout_job = self.after_idle(self._resize)

    def _resize(self):
        self.layout_job = None
        width = self.winfo_width()
        side_by_side = self.photo is not None and width > self._px(800)
        self.form_side.grid_configure(columnspan=1 if side_by_side else 2)
        if side_by_side:
            self.visual.grid(row=0, column=1, sticky='nsew')
        else:
            self.visual.grid_remove()
        form_width = min(self._px(360), max(self._px(180),
                         (width // 2 if side_by_side else width) - self._px(48)))
        self.form.place_configure(width=form_width)
        self.description.configure(wraplength=form_width)
        self.status_label.configure(wraplength=form_width - self._px(24))

    def _schedule_photo(self, event):
        if self.photo_job is not None:
            self.after_cancel(self.photo_job)
            self.photo_job = None
        if event.width > 1 and event.height > 1:
            self.photo_job = self.after_idle(self._draw_photo, event.width, event.height)

    def _draw_photo(self, width, height):
        self.photo_job = None
        fitted = ImageOps.fit(self.photo, (width, height), Image.Resampling.LANCZOS, centering=(.5, .58))
        self.photo_label.image = ImageTk.PhotoImage(fitted, master=self)
        self.photo_label.configure(image=self.photo_label.image)

    def set_status(self, message='', *, error=False):
        self.status.set(message)
        if message:
            background = '#fff6f7' if error else SURFACE
            self.status_panel.configure(bg=background, highlightthickness=int(error), highlightbackground='#efd3d8')
            self.status_label.configure(bg=background, fg='#a52333' if error else MUTED)
            self.status_panel.grid(sticky='ew', pady=(self._px(12), 0))
        else:
            self.status_panel.grid_remove()
