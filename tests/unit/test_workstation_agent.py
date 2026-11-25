"""The alarm loops locally and remains on during a lost server connection."""
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock
import sys
import pytest


def load_agent():
    spec=importlib.util.spec_from_file_location('test_agent',Path(__file__).resolve().parents[2]/'workstation'/'agent.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_siren_is_valid_and_audio_loops_until_stopped(tmp_path,monkeypatch):
    agent=load_agent();sound=MagicMock(SND_FILENAME=1,SND_ASYNC=2,SND_LOOP=4)
    monkeypatch.setitem(sys.modules,'winsound',sound);monkeypatch.setattr(agent.tempfile,'gettempdir',lambda:str(tmp_path))
    player=agent.AlarmPlayer();player.set(True);player.set(True)
    sound.PlaySound.assert_called_once_with(str(player.path),7)
    with agent.wave.open(str(player.path)) as wav:
        assert wav.getnframes()/wav.getframerate()==2
    player.set(False);sound.PlaySound.assert_called_with(None,0)


def test_network_failure_never_silences_active_alarm(monkeypatch):
    agent=load_agent();player=MagicMock();player.active=False;monkeypatch.setattr(agent,'AlarmPlayer',lambda:player)
    monkeypatch.setattr(agent,'foreground_process',lambda:'notepad.exe')
    response=MagicMock();response.__enter__.return_value=response
    monkeypatch.setattr(agent,'urlopen',MagicMock(side_effect=[response,OSError('offline')]))
    monkeypatch.setattr(agent.json,'load',lambda _: {'alarm':True})
    waits=iter([None,KeyboardInterrupt()])
    def sleep(_):
        value=next(waits)
        if value:raise value
    from types import SimpleNamespace
    monkeypatch.setattr(agent,'time',SimpleNamespace(sleep=sleep))
    with pytest.raises(KeyboardInterrupt):agent.run_agent({'server_url':'https://school.example','token':'test-only'})
    player.set.assert_called_once_with(True)


def test_cleartext_credentials_are_refused_over_classroom_network():
    agent=load_agent()
    with pytest.raises(ValueError,match='HTTPS'):agent.run_agent({'server_url':'http://10.0.0.1:8080','token':'test-only'})


def test_capture_only_after_exam_assignment_and_final_silence_ack(monkeypatch):
    import json
    import threading
    from workstation import screens
    agent=load_agent()
    player=MagicMock();player.active=False
    monkeypatch.setattr(agent,'AlarmPlayer',lambda:player)
    monkeypatch.setattr(agent,'foreground_process',lambda:'notepad.exe')
    captured=MagicMock(return_value=b'jpeg')
    monkeypatch.setattr(screens,'capture',captured)
    requests=[]
    replies=iter([{'alarm':False,'capture_allowed':False},
                  {'alarm':False,'capture_allowed':True,'capture_run_id':4},
                  {'accepted':True},{'alarm':False}])
    def send(req,timeout):
        from io import BytesIO
        requests.append(req)
        return BytesIO(json.dumps(next(replies)).encode())
    monkeypatch.setattr(agent,'urlopen',send)
    stop=threading.Event()
    messages=[]
    def update(event):
        messages.append(event)
        if len(messages)==2:
            stop.set()
    agent.run_agent({'server_url':'https://school.example','token':'test','screen_capture':True},stop,update)
    captured.assert_called_once()
    assert [r.full_url.rsplit('/',1)[-1] for r in requests]==['heartbeat','heartbeat','frame','heartbeat']
    assert requests[2].get_header('X-velarora-run')=='4'
    assert json.loads(requests[-1].data)['alarm_active'] is False


def test_dual_monitor_image_is_resized_and_all_screens_requested(monkeypatch):
    from io import BytesIO
    from PIL import Image
    from workstation import screens
    grab=MagicMock(return_value=Image.new('RGB',(3840,1080),'black'))
    monkeypatch.setattr(screens.ImageGrab,'grab',grab)
    with Image.open(BytesIO(screens.capture())) as picture:
        assert picture.size==(1920,540)
    grab.assert_called_once_with(all_screens=True,include_layered_windows=True)


def test_pause_mode_shows_overlay_without_playing_siren(monkeypatch):
    from io import BytesIO
    from types import SimpleNamespace

    from workstation import exam_pause, screens, usb_storage

    agent = load_agent()
    pause = SimpleNamespace(active=False)
    transitions = []

    def set_pause(active, reason=None):
        if active != pause.active:
            transitions.append((active, reason))
            pause.active = active

    pause.set = set_pause
    monkeypatch.setattr(exam_pause, 'ExamPause', lambda: pause)
    monkeypatch.setattr(usb_storage, 'connected_usb_disks', lambda: set())
    siren = MagicMock(side_effect=AssertionError('Pause must not create the siren'))
    monkeypatch.setattr(agent, 'AlarmPlayer', siren)
    monkeypatch.setattr(agent, 'foreground_process', lambda: 'notepad.exe')
    captured = MagicMock(return_value=b'jpeg')
    monkeypatch.setattr(screens, 'capture', captured)
    replies = iter([
        {'alarm': True, 'application': 'Claude', 'capture_allowed': True, 'capture_run_id': 4},
        {'alarm': False, 'capture_allowed': True, 'capture_run_id': 4},
        {'accepted': True},
    ])
    requests = []

    def send(request, timeout):
        requests.append(request)
        return BytesIO(agent.json.dumps(next(replies)).encode())

    monkeypatch.setattr(agent, 'urlopen', send)
    monkeypatch.setattr(agent.time, 'sleep', MagicMock(side_effect=[None, KeyboardInterrupt()]))
    with pytest.raises(KeyboardInterrupt):
        agent.run_agent({'server_url': 'https://school.example', 'token': 'test',
                         'screen_capture': True, 'pause_screen': True})

    assert transitions == [(True, 'Claude'), (False, None)]
    siren.assert_not_called()
    captured.assert_called_once()
    first, second = (agent.json.loads(req.data) for req in requests[:2])
    assert first['pause_screen'] and first['process'] == 'notepad.exe'
    assert second['alarm_active'] and second['process'] == ''
    assert first['usb_storage'] == second['usb_storage']


def test_usb_snapshot_is_anonymous_and_rearms_after_removal(monkeypatch):
    from ctypes import cast, POINTER
    from ctypes.wintypes import DWORD

    from workstation import usb_storage

    nodes = {1: 'USBSTOR\\Disk', 2: 'SCSI\\Disk', 3: 'USB\\VID_1234', 4: 'NVME\\Disk',
             5: 'PCI\\Controller'}
    parents = {2: 3, 4: 5}

    def read_id(node, buffer, size, flags):
        buffer.value = nodes[node]
        return 0

    def read_parent(pointer, node, flags):
        if node not in parents:
            return 1
        cast(pointer, POINTER(DWORD))[0] = parents[node]
        return 0

    from types import SimpleNamespace

    config = SimpleNamespace(CM_Get_Device_IDW=read_id, CM_Get_Parent=read_parent)
    assert usb_storage.usb_disk_id(config, 1) == nodes[1].upper()
    assert usb_storage.usb_disk_id(config, 2) == nodes[2].upper()
    assert usb_storage.usb_disk_id(config, 4) is None

    snapshots = iter([{nodes[1]}, {nodes[1]}, set(), {nodes[1]}])
    monkeypatch.setattr(usb_storage, 'connected_usb_disks', lambda: next(snapshots))
    scanner = usb_storage.UsbStorage()
    first = scanner.snapshot()
    assert scanner.snapshot() == first
    assert nodes[1] not in first['devices']
    assert scanner.snapshot()['devices'] == []
    reinserted = scanner.snapshot()
    assert reinserted['session'] == first['session']
    assert reinserted['devices'] != first['devices']
