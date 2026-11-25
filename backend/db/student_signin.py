"""Bind a roster student to an authenticated workstation during a teacher's exam."""

from backend.db._core import _conn, _now
from backend.db.agent_capture import assignment
from backend.db.audit import _insert_audit
from backend.db.user_passwords import _DUMMY_HASH, _verify_pw


class StudentNotOnRoster(Exception):
    pass


def signed_in_student(run_id: int, computer_id: int) -> dict | None:
    row = _conn().execute(
        """SELECT student_number, display_name FROM exam_student_signin
           WHERE run_id=? AND computer_id=?""",
        (run_id, computer_id),
    ).fetchone()
    return dict(row) if row else None


def sign_in_student(computer_id: int, run_id: int, student_number: str, password: str) -> dict | None:
    conn = _conn()
    if assignment(computer_id) != run_id:
        raise PermissionError("This PC is waiting for its teacher to start the exam.")
    student = conn.execute(
        """SELECT s.id, s.student_number, s.display_name, s.hashed_password
           FROM student_roster s JOIN monitoring_run r ON r.started_by=s.teacher_id
           WHERE r.id=? AND s.student_number=?""",
        (run_id, student_number.strip().upper()),
    ).fetchone()
    verified = _verify_pw(password, student["hashed_password"] if student else _DUMMY_HASH)
    if student is None:
        raise StudentNotOnRoster
    if not verified:
        return None

    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if assignment(computer_id) != run_id:
            raise PermissionError("The exam changed. Wait for the current exam and try again.")
        current = conn.execute('SELECT * FROM student_roster WHERE id=?', (student['id'],)).fetchone()
        if current is None or any(current[key] != student[key] for key in ('student_number', 'hashed_password')):
            raise PermissionError('The student account changed. Enter your current details and try again.')
        matches = conn.execute(
            """SELECT computer_id, student_id, display_name, student_number FROM exam_student_signin
               WHERE run_id=? AND (computer_id=? OR student_id=? OR student_number=?)""",
            (run_id, computer_id, student["id"], current['student_number']),
        ).fetchall()
        if matches:
            if any(row["computer_id"] != computer_id or row["student_id"] != student["id"] for row in matches):
                raise PermissionError("This PC or student already has a sign-in for this exam. Ask your teacher.")
        else:
            conn.execute(
                "INSERT INTO exam_student_signin (run_id,computer_id,student_id,student_number,display_name,signed_in_at) "
                "VALUES (?,?,?,?,?,?)",
                (run_id, computer_id, student["id"], current['student_number'], current['display_name'], _now()),
            )
            _insert_audit(conn, "student.exam_signin", entity="student_roster", entity_id=student["id"])
    identity = matches[0] if matches else current
    return {"student_number": identity["student_number"], "display_name": identity["display_name"]}
