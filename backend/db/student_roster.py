"""Teacher-owned rosters for student exam accounts."""

import re

from backend.db._core import _conn, _now
from backend.db.audit import _insert_audit
from backend.db.user_passwords import _hash_pw, validate_password


def list_students(teacher_id: int) -> list[dict]:
    rows = _conn().execute(
        """SELECT id, student_number, display_name
           FROM student_roster WHERE teacher_id = ?
           ORDER BY display_name COLLATE NOCASE, student_number""",
        (teacher_id,),
    )
    return [dict(row) for row in rows]


def validate_student_number(student_number: str) -> str:
    number = student_number.strip()
    if not re.fullmatch(r'[0-9]{9}', number):
        raise ValueError('Enter a student number with exactly 9 digits.')
    return number


def _student_fields(student_number: str, display_name: str) -> tuple[str, str]:
    number = validate_student_number(student_number)
    name = display_name.strip()
    if not 1 <= len(name) <= 100:
        raise ValueError("Enter a student name between 1 and 100 characters.")
    return number, name


def add_student(teacher_id: int, student_number: str, display_name: str, password: str) -> int:
    number, name = _student_fields(student_number, display_name)
    validate_password(password)
    password_hash = _hash_pw(password)

    conn = _conn()
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        _require_available_number(conn, number)
        row = conn.execute(
            """INSERT INTO student_roster (teacher_id, student_number, display_name, hashed_password, created_at)
               VALUES (?, ?, ?, ?, ?)
               RETURNING id""",
            (teacher_id, number, name, password_hash, _now()),
        ).fetchone()
        student_id = row["id"]
        _insert_audit(conn, "student.create", user_id=teacher_id, entity="student_roster", entity_id=student_id)
    return student_id


def _require_available_number(c, number, student_id=None):
    if c.execute('SELECT 1 FROM student_roster WHERE student_number=? AND (? IS NULL OR id<>?)',
                 (number, student_id, student_id)).fetchone():
        raise ValueError('That student number is already in use.')


def _require_editable(c, teacher_id, student_id):
    if not c.execute('SELECT 1 FROM student_roster WHERE id=? AND teacher_id=?', (student_id, teacher_id)).fetchone():
        raise PermissionError('This student is not on your roster.')
    if c.execute("SELECT 1 FROM exam_student_signin a JOIN monitoring_run r ON r.id=a.run_id "
                 "WHERE a.student_id=? AND r.status='running' LIMIT 1", (student_id,)).fetchone():
        raise ValueError('This student is signed into an active exam. End the exam first.')


def update_student(teacher_id: int, student_id: int, student_number: str,
                   display_name: str, password: str | None = None) -> None:
    number, name = _student_fields(student_number, display_name)
    password_hash = None
    if password:
        validate_password(password)
        password_hash = _hash_pw(password)
    c = _conn()
    with c:
        c.execute('BEGIN IMMEDIATE')
        _require_editable(c, teacher_id, student_id)
        _require_available_number(c, number, student_id)
        c.execute('UPDATE student_roster SET student_number=?, display_name=?, '
                  'hashed_password=COALESCE(?, hashed_password) WHERE id=? AND teacher_id=?',
                  (number, name, password_hash, student_id, teacher_id))
        _insert_audit(c, 'student.update', user_id=teacher_id, entity='student_roster', entity_id=student_id)


def delete_student(teacher_id: int, student_id: int) -> None:
    c = _conn()
    with c:
        c.execute('BEGIN IMMEDIATE')
        _require_editable(c, teacher_id, student_id)
        c.execute('DELETE FROM student_roster WHERE id=? AND teacher_id=?', (student_id, teacher_id))
        _insert_audit(c, 'student.delete', user_id=teacher_id, entity='student_roster', entity_id=student_id)
