"""Velarora interactive Windows workstation agent. Run in the student's desktop session."""
import argparse
import ctypes
import getpass
from ctypes import wintypes
import json
import logging
import math
import os
from pathlib import Path
import struct
import tempfile
import time
from urllib.request import Request,urlopen
from urllib.parse import urlparse, quote
import wave
import psutil

log=logging.getLogger('velarora-agent')
PAUSE_CONNECTION_TIMEOUT = 30


def foreground_process():
    ctypes.windll.user32.GetForegroundWindow.restype=wintypes.HWND
    hwnd=ctypes.windll.user32.GetForegroundWindow()
    pid=wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(hwnd),ctypes.byref(pid))
    try:
        name=psutil.Process(pid.value).name().lower()
        return name if name.endswith(".exe") else ""
    except (psutil.Error,ValueError):
        return ''


def make_siren(path):
    rate=16000
    samples=bytearray()
    for i in range(rate*2):
        frequency=850 if i<rate else 1200
        envelope=min(1,i/100,(rate*2-i)/100)
        samples.extend(struct.pack('<h',int(16000*envelope*math.sin(2*math.pi*frequency*i/rate))))
    with wave.open(str(path),'wb') as output:
        output.setnchannels(1);output.setsampwidth(2);output.setframerate(rate);output.writeframes(samples)


class AlarmPlayer:
    def __init__(self):
        import winsound
        self.audio=winsound
        self.active=False
        self.path=Path(tempfile.gettempdir())/'velarora-workstation-alarm.wav'
        make_siren(self.path)
    def set(self,active):
        if active==self.active:
            return
        if active:
            self.audio.PlaySound(str(self.path),self.audio.SND_FILENAME|self.audio.SND_ASYNC|self.audio.SND_LOOP)
        else:
            self.audio.PlaySound(None,0)
        self.active=active


def validate_config(config):
    url=config['server_url'].rstrip('/')
    parsed=urlparse(url)
    if parsed.scheme not in ('http','https') or not parsed.hostname or (parsed.scheme!='https' and parsed.hostname not in ('127.0.0.1','localhost','::1')):
        raise ValueError('Use an HTTPS server URL for classroom-network credentials.')
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Use a plain server URL without credentials or query parameters.')
    if not config.get('token') or len(config['token']) > 256:
        raise ValueError('Download a valid agent configuration from Workstation setup.')
    return url


def send_to_server(url, token, route, body, content_type='application/json', extra=None):
    request = Request(url+'/api/workstation/'+route, data=body, method='POST',
        headers={'Authorization':'Bearer '+token,'Content-Type':content_type,**(extra or {})})
    with urlopen(request, timeout=8) as response:
        return json.load(response)


def submit_student_signin(config, run_id, student_number, password):
    data = json.dumps({'run_id':run_id,'student_number':student_number,'password':password}).encode()
    return send_to_server(validate_config(config), config['token'], 'student-sign-in', data)


def run_agent(config, stop_event=None, status=None, ready_to_capture=None):
    url=validate_config(config)
    pause_screen = config.get('pause_screen') is True
    if pause_screen:
        from workstation.exam_pause import ExamPause

        pause = ExamPause()
        try:
            return _poll(config, url, pause, stop_event, status, pause_screen=True,
                         ready_to_capture=ready_to_capture)
        finally:
            pause.set(False)
    return _poll(config, url, AlarmPlayer(), stop_event, status, ready_to_capture=ready_to_capture)


def _poll(config, url, response, stop_event, status, *, pause_screen=False, ready_to_capture=None):
    last_contact = time.monotonic() if pause_screen or ready_to_capture else None
    student_signin = None
    effect = 'screen pause' if pause_screen else 'alarm'
    usb = None
    if pause_screen:
        from workstation.usb_storage import UsbStorage

        usb = UsbStorage()

    def report(message, connected=False, student_signin=None):
        if status:
            status({'message':message,'connected':connected,'alarm':response.active,
                    'student_signin':student_signin})
    def send(route, body, content_type='application/json', extra=None):
        return send_to_server(url, config['token'], route, body, content_type, extra)
    while True:
        if stop_event is not None and stop_event.is_set():
            if not response.active:
                try:
                    final=send('heartbeat',json.dumps({'process':'','alarm_active':False,
                                                      'pause_screen':pause_screen}).encode())
                    if pause_screen:
                        response.set(bool(final['alarm']), reason=final.get('application'))
                    else:
                        response.set(bool(final['alarm']))
                except Exception as exc:
                    log.warning('Final silence acknowledgement unavailable: %s',type(exc).__name__)
                if not response.active:
                    report('Disconnected. Screen capture stopped.')
                    return
            stop_event.clear()
        try:
            capable=bool(config.get('screen_capture'))
            ready = ready_to_capture is None or (
                student_signin and ready_to_capture(student_signin['run_id'])
            )
            observing = ready and not (pause_screen and response.active)
            process = foreground_process() if observing else ''
            from workstation.app_presence import snapshot, window_boxes
            sample={'process':process,'alarm_active':response.active,'capture_capable':capable,
                    'pause_screen':pause_screen,'native_apps':snapshot() if observing else None,
                    'native_windows':window_boxes(all_screens=True) if observing else None}
            if usb is not None:
                try:
                    sample['usb_storage'] = usb.snapshot()
                except OSError as exc:
                    log.warning('Could not check USB storage: %s', type(exc).__name__)
            desired=send('heartbeat',json.dumps(sample).encode())
            if last_contact is not None:
                last_contact = time.monotonic()
            if pause_screen:
                response.set(bool(desired['alarm']), reason=desired.get('application'))
            else:
                response.set(bool(desired['alarm']))
            student_signin = desired.get('student_signin')
            if pause_screen and response.active:
                report('Exam paused. Waiting for your teacher to resume.',True,student_signin)
            elif student_signin and not student_signin['student']:
                report('Exam ready. Sign in to start monitoring.',True,student_signin)
            elif student_signin and ready_to_capture and not ready_to_capture(student_signin['run_id']):
                report('Student signed in. Starting monitoring…',True,student_signin)
            elif capable and desired.get('capture_allowed'):
                from workstation.screens import capture
                raw=capture()
                after=foreground_process()
                send('frame',raw,'image/jpeg',{
                    'X-Velarora-Run':str(desired['capture_run_id']),
                    'X-Velarora-Process':quote(process if process==after else '',safe=''),
                    'X-Velarora-User':quote(getpass.getuser(),safe=''),
                })
                report('Monitoring this PC. All connected screens are being sent.',True,student_signin)
            else:
                report('Connected. Waiting for the teacher to start an exam.',True,student_signin)
        except Exception as exc:
            log.warning('Server connection unavailable: %s',type(exc).__name__)
            expired = last_contact is not None and time.monotonic() - last_contact >= PAUSE_CONNECTION_TIMEOUT
            if pause_screen and response.active and expired:
                response.set(False)
            if expired:
                student_signin = None
            report(f'Connection unavailable. Retrying. Active {effect}: {"yes" if response.active else "no"}.',
                   student_signin=student_signin)
        if stop_event is not None:
            stop_event.wait(1)
        else:
            time.sleep(1)


if __name__=='__main__':
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    parser=argparse.ArgumentParser();parser.add_argument('--config',required=True)
    parser.add_argument('--pause-screen', action='store_true', help='Pause this PC instead of playing an alarm.')
    args=parser.parse_args()
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    if os.name!='nt':
        raise SystemExit('The workstation agent runs on Windows.')
    config = json.loads(Path(args.config).read_text(encoding='utf-8-sig'))
    if args.pause_screen:
        config['pause_screen'] = True
    run_agent(config)
