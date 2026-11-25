"""All foreground applications and export rows for a teacher-owned exam."""
from backend.db._core import _conn
from backend.db.teacher_scope import require_run


def application_summary(run_id, student_number=None):
    require_run(run_id)
    return [dict(r) for r in _conn().execute('SELECT foreground_app AS application,COUNT(*) AS samples '
        'FROM detection_event WHERE run_id=? AND (? IS NULL OR student_number = ? COLLATE NOCASE) AND foreground_app IS NOT NULL '
        'GROUP BY foreground_app ORDER BY samples DESC,application',(run_id, student_number, student_number))]


def run_activity(run_id, student_number=None):
    require_run(run_id)
    return [dict(r) for r in _conn().execute("SELECT e.detected_at,c.name AS computer,"
        "COALESCE(e.student_name || ' (' || e.student_number || ')',u.username,e.os_username,'') AS student,COALESCE(e.foreground_app,'') AS foreground_app,"
        "e.student_number,COALESCE(dc.name,(SELECT GROUP_CONCAT(label.name, ', ') FROM notification n "
        "JOIN detection_class label ON label.id=n.class_id WHERE n.event_id=e.id),'') AS class_name,"
        "d.confidence,d.box_x1,d.box_y1,d.box_x2,d.box_y2 "
        "FROM detection_event e JOIN computer c ON c.id=e.computer_id "
        "LEFT JOIN user u ON u.id=e.user_id LEFT JOIN detection d ON d.event_id=e.id "
        "LEFT JOIN detection_class dc ON dc.id=d.class_id WHERE e.run_id=? AND (? IS NULL OR e.student_number = ? COLLATE NOCASE) ORDER BY e.detected_at DESC,e.id DESC",(run_id, student_number, student_number))]
