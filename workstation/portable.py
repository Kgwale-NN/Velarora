"""Visible, consent-based launcher for the portable campus workstation client."""
import argparse
import ctypes
from ctypes import wintypes
import json
import logging
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from urllib.error import HTTPError, URLError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from workstation.agent import run_agent, submit_student_signin, validate_config
from workstation import screens
from workstation.student_login import StudentLogin


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--self-test',type=Path)
    parser.add_argument('--config', type=Path, help='Path to the workstation configuration.')
    args=parser.parse_args()
    if args.self_test:
        import psutil
        from workstation.app_presence import snapshot
        check=tk.Tk()
        check.withdraw()
        check.update_idletasks()
        args.self_test.write_text(json.dumps({'tk':tk.TkVersion,'pillow':bool(screens.capture),
                                             'psutil':psutil.__version__,
                                             'native_verification':snapshot() is not None}),encoding='utf-8')
        check.destroy()
        return
    home=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).parent
    logging.basicConfig(filename=home/'agent.log',level=logging.WARNING,
                        format='%(asctime)s %(levelname)s %(message)s')
    root=tk.Tk()
    root.title('Velarora — Campus PC')
    root.geometry('620x550')
    root.minsize(540,550)
    root.configure(bg='#ffffff')
    kernel=ctypes.windll.kernel32
    kernel.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR]
    kernel.CreateMutexW.restype=wintypes.HANDLE
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    mutex=kernel.CreateMutexW(None,False,'Local\\VelaroraWorkstationAgent')
    if not mutex or kernel.GetLastError()==183:
        messagebox.showinfo('Velarora','The workstation agent is already running on this PC.')
        if mutex:
            kernel.CloseHandle(mutex)
        root.destroy()
        return
    try:
        config=json.loads((args.config or home/'agent.json').read_text(encoding='utf-8-sig'))
        validate_config(config)
    except Exception:
        messagebox.showerror('Configuration needed',
            'Put the configuration downloaded from Workstation setup next to this app and rename it agent.json.')
        kernel.CloseHandle(mutex)
        root.destroy()
        return
    box=ttk.Frame(root,padding=24)
    box.pack(fill='both',expand=True)
    ttk.Label(box,text='Connect this campus PC',font=('Segoe UI',19,'bold')).pack(anchor='w')
    ttk.Label(box,text=config.get('computer_name','Classroom PC'),font=('Segoe UI',12)).pack(anchor='w',pady=(8,0))
    ttk.Label(box,text=config['server_url'],wraplength=550).pack(anchor='w',pady=(6,16))
    allowed=tk.BooleanVar(value=False)
    consent=ttk.Checkbutton(box,variable=allowed,text='Allow all screens and foreground app names to be sent during the exam.')
    consent.pack(anchor='w')
    pause_screen = config.get('pause_screen') is True
    release_note = ('A prohibited app or newly connected USB storage can pause this screen. The teacher can resume it.'
                    if pause_screen else 'The teacher can stop alarms.')
    ttk.Label(box,text='The teacher can view and save screenshots. ' + release_note,
              wraplength=550).pack(anchor='w',pady=(8,16))
    message=tk.StringVar(value='Not connected. Tick the permission box, then press Connect.')
    ttk.Label(box,textvariable=message,wraplength=550).pack(anchor='w',pady=(0,16))
    events=queue.Queue()
    signin_events=queue.Queue()
    stop=threading.Event()
    state={'alarm':False}
    worker=None
    closing=False
    signin_busy=False
    ready_run_id=None

    def ready_to_capture(run_id):
        return ready_run_id == run_id

    def work():
        try:
            run_agent(config,stop,events.put,ready_to_capture)
        except Exception as exc:
            logging.warning('Agent stopped: %s',type(exc).__name__)
            events.put({'message':'Could not start. Check agent.log or ask your administrator.',
                        'alarm':False,'student_signin':None})
    def begin():
        nonlocal worker
        if worker is not None and worker.is_alive():
            return
        if not allowed.get():
            messagebox.showinfo('Permission needed','Please tick the permission box before connecting.')
            return
        stop.clear()
        worker=threading.Thread(target=work,daemon=True)
        worker.start()
        message.set('Connecting…')
    def disconnect():
        if state['alarm']:
            if pause_screen:
                messagebox.showinfo('Exam paused','Ask the teacher to resume the screen on their dashboard first.')
            else:
                messagebox.showinfo('Exam alarm','Ask the teacher to stop the alarm on their dashboard first.')
            return False
        if state.get('student_signin') and state.get('connected'):
            messagebox.showinfo('Exam in progress','Your teacher can end the exam before you disconnect.')
            return False
        stop.set()
        return True
    def close():
        nonlocal closing
        closing=disconnect()
    def sign_in():
        nonlocal signin_busy
        current = state.get('student_signin')
        number = signin_window.number.get().strip()
        password = signin_window.password.get()
        if signin_busy or not current or current.get('student'):
            return
        if not number or not password:
            signin_window.set_status('Enter your student number and password.', error=True)
            return
        if len(number) != 9 or not number.isascii() or not number.isdigit():
            signin_window.set_status('Enter a student number with exactly 9 digits.', error=True)
            return
        run_id = current['run_id']
        signin_window.password.set('')
        signin_busy = True
        signin_window.set_status()
        signin_window.button.configure(state='disabled')
        signin_window.set_busy(True)

        def send():
            try:
                saved = submit_student_signin(config, run_id, number, password)
                signin_events.put((run_id, saved['student_signin'], ''))
            except HTTPError as error:
                messages = {
                    401: 'Incorrect password. Try again.',
                    404: 'Student number not found on this exam roster. Check the number or ask your teacher.',
                    409: 'This exam or workstation changed. Ask your teacher before trying again.',
                    422: 'Enter a valid student number and password.',
                    429: 'Too many attempts. Wait a few minutes and try again.',
                }
                signin_events.put((run_id, None, messages.get(error.code, 'Your sign-in could not be saved.')))
            except (URLError, OSError, ValueError, KeyError):
                signin_events.put((run_id, None, 'Could not reach Velarora. Check the connection and try again.'))

        threading.Thread(target=send, daemon=True).start()

    def tick():
        nonlocal closing, signin_busy, ready_run_id
        previous_signin = state.get('student_signin')
        while not events.empty():
            event=events.get_nowait()
            state.update(event)
            prefix = 'ALARM — ask the teacher to stop it. ' if state['alarm'] and not pause_screen else ''
            message.set(prefix + event['message'])
        current_signin = state.get('student_signin')
        if (previous_signin or {}).get('run_id') != (current_signin or {}).get('run_id'):
            signin_window.number.set('')
            signin_window.password.set('')
            signin_window.set_status('')
            signin_busy = False
        while not signin_events.empty():
            run_id, saved, error = signin_events.get_nowait()
            if current_signin and current_signin['run_id'] == run_id:
                signin_busy = bool(saved)
                signin_window.set_status(error, error=bool(error))
        signed_student = current_signin.get('student') if current_signin else None
        if signed_student:
            signin_window.number.set('')
            signin_window.password.set('')
            signin_busy = False
        identity.set(f"Signed in as {signed_student['display_name']} · {signed_student['student_number']}"
                     if signed_student else '')
        show_signin = bool(current_signin and not signed_student and not state['alarm'])
        if show_signin and signin_window.state() == 'withdrawn':
            signin_window.deiconify()
            signin_window.attributes('-fullscreen', True)
            signin_window.lift()
            signin_window.number_entry.focus_force()
        elif not show_signin and signin_window.state() != 'withdrawn':
            signin_window.withdraw()
        ready_run_id = current_signin['run_id'] if signed_student else None
        can_sign_in = bool(current_signin and not signed_student and not signin_busy and not state['alarm'])
        for control in (signin_window.number_entry, signin_window.password_entry, signin_window.button):
            control.configure(state='normal' if can_sign_in else 'disabled')
        signin_window.set_busy(signin_busy and show_signin)
        if closing and state['alarm']:
            closing=False
        running=worker is not None and worker.is_alive()
        connect.configure(state='disabled' if running else 'normal')
        consent.configure(state='disabled' if running else 'normal')
        if closing and not running:
            kernel.CloseHandle(mutex)
            root.destroy()
            return
        root.after(250,tick)
    controls=ttk.Frame(box)
    controls.pack(anchor='w')
    connect=ttk.Button(controls,text='Connect',command=begin)
    connect.pack(side='left',padx=(0,12))
    ttk.Button(controls,text='Disconnect',command=disconnect).pack(side='left')
    identity = tk.StringVar()
    ttk.Label(box,textvariable=identity,wraplength=550).pack(anchor='w',pady=(20,0))
    signin_window = StudentLogin(root, sign_in)
    root.protocol('WM_DELETE_WINDOW',close)
    tick()
    root.mainloop()


if __name__=='__main__':
    main()
