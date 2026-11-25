"""Authenticated workstation samples use server-owned exam/teacher IDs, never client-supplied IDs."""
import json

from backend.db._core import _conn,_now
from backend.db.application_policy import normalize_process,is_blocked
from backend.db.detection_events import insert_event
from backend.db.student_signin import signed_in_student
from backend.db.workstation_alarms import raise_alarm


def _record_usb_storage(c, computer_id, run, previous, sample):
    current = set(sample['devices'])
    baseline = (sample['session'], sorted(current))
    previous_session, previous_devices = json.loads(previous) if previous else (None, [])
    serialized = json.dumps(baseline)
    if serialized != previous:
        c.execute('UPDATE computer_agent SET usb_snapshot=? WHERE computer_id=?',
                  (serialized, computer_id))
    if not run or previous_session != sample['session'] or not current.difference(previous_devices):
        return

    event = insert_event(computer_id, [], run_id=run['id'], had_detection=True, _commit=False)
    name = 'USB storage inserted'
    c.execute('INSERT OR IGNORE INTO detection_class(name,color_hex,created_at) VALUES (?,?,?)',
              (name, '#2474aa', _now()))
    class_id = c.execute('SELECT id FROM detection_class WHERE name=?', (name,)).fetchone()[0]
    c.execute('INSERT INTO notification(event_id,class_id,created_at) VALUES (?,?,?)',
              (event, class_id, _now()))
    raise_alarm(c, run['id'], computer_id, event, name, 'usb')


def heartbeat(computer_id,process,alarm_active=None,pause_screen=False,usb_storage=None):
    process=normalize_process(process) if process else ''
    c=_conn()
    with c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('UPDATE computer_agent SET pause_screen=? WHERE computer_id=? AND pause_screen<>?',
                  (int(pause_screen),computer_id,int(pause_screen)))
        if alarm_active is not None:
            c.execute('UPDATE computer_agent SET audio_active=? WHERE computer_id=?',(int(alarm_active),computer_id))
        previous=c.execute('SELECT last_app,last_run_id,usb_snapshot FROM computer_agent WHERE computer_id=?',(computer_id,)).fetchone()
        run=c.execute("SELECT r.*, co.host_address FROM monitoring_run r JOIN run_computer rc ON rc.run_id=r.id "
            "JOIN computer co ON co.id=rc.computer_id JOIN user u ON u.id=r.started_by JOIN role role ON role.id=u.role_id "
            "WHERE rc.computer_id=? AND r.status='running' AND u.is_active=1 AND role.name='teacher' "
            "ORDER BY r.id DESC LIMIT 1",(computer_id,)).fetchone()
        student_required = run and run['host_address'].startswith('agent:')
        student = signed_in_student(run['id'], computer_id) if student_required else None
        monitoring = run if not student_required or student else None
        if pause_screen:
            c.execute('UPDATE workstation_alarm SET stopped_at=? WHERE computer_id=? AND stopped_at IS NULL '
                      'AND run_id<>?',(_now(),computer_id,run['id'] if run else 0))
            if previous and usb_storage is not None:
                _record_usb_storage(c, computer_id, monitoring, previous['usb_snapshot'], usb_storage)
        overlay_visible = pause_screen and alarm_active
        if overlay_visible:
            process = (previous['last_app'] or '') if previous else ''
        active=c.execute('SELECT id FROM workstation_alarm WHERE computer_id=? AND stopped_at IS NULL',(computer_id,)).fetchone()
        same=bool(previous and run and previous['last_app']==process and previous['last_run_id']==run['id'])
        event=None
        if monitoring and process and not same and not overlay_visible:
            identity=c.execute('SELECT user_id,os_username FROM detection_event WHERE run_id=? AND computer_id=? '
                'AND os_username IS NOT NULL ORDER BY id DESC LIMIT 1',(run['id'],computer_id)).fetchone()
            event=insert_event(computer_id, [], run_id=run['id'], user_id=identity['user_id'] if identity else None,
                               os_username=identity['os_username'] if identity else None,
                               foreground_app=process, _commit=False)

        if monitoring and process and not active and not overlay_visible and is_blocked(run['started_by'],process):
            stopped=c.execute('SELECT id FROM workstation_alarm WHERE run_id=? AND computer_id=? AND app_name=? AND stopped_at IS NOT NULL ORDER BY id DESC LIMIT 1',
                              (run['id'],computer_id,process)).fetchone()
            if not (stopped and same):
                if event is None:
                    event=insert_event(computer_id, [], run_id=run['id'], foreground_app=process,
                                       had_detection=True, _commit=False)
                else:
                    c.execute('UPDATE detection_event SET had_detection=1 WHERE id=?',(event,))
                c.execute("INSERT OR IGNORE INTO detection_class(name,color_hex,created_at) VALUES (?,'#dddddd',?)",(process,_now()))
                cls=c.execute('SELECT id FROM detection_class WHERE name=?',(process,)).fetchone()[0]
                c.execute('INSERT INTO notification(event_id,class_id,created_at) VALUES (?,?,?)',(event,cls,_now()))
                raise_alarm(c,run['id'],computer_id,event,process)
        c.execute('UPDATE computer_agent SET last_seen=?,last_app=?,last_run_id=? WHERE computer_id=?',
                  (_now(),process if monitoring else '',run['id'] if run else None,computer_id))
        alarm=c.execute('SELECT id,app_name FROM workstation_alarm WHERE computer_id=? AND stopped_at IS NULL',(computer_id,)).fetchone()
    return {'alarm':bool(alarm),'alarm_id':alarm['id'] if alarm else None,'application':alarm['app_name'] if alarm else None,
            'exam_active':bool(run),'poll_seconds':1,
            'student_signin': {'run_id': run['id'], 'student': student} if student_required else None}
