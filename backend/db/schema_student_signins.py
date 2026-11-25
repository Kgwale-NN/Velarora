"""Preserve the exam sign-in identity when a roster account changes or is deleted."""

SIGNIN_TABLE = """(
 run_id INTEGER NOT NULL,
 computer_id INTEGER NOT NULL,
 student_id INTEGER REFERENCES student_roster(id) ON DELETE SET NULL,
 student_number TEXT NOT NULL COLLATE NOCASE,
 display_name TEXT NOT NULL,
 signed_in_at TEXT NOT NULL,
 FOREIGN KEY(run_id,computer_id) REFERENCES run_computer(run_id,computer_id) ON DELETE CASCADE,
 PRIMARY KEY(run_id,computer_id),
 UNIQUE(run_id,student_id),
 UNIQUE(run_id,student_number))"""


def migrate_student_signins(c):
    columns = {row[1] for row in c.execute('PRAGMA table_info(exam_student_signin)')}
    if not columns:
        c.execute('CREATE TABLE exam_student_signin ' + SIGNIN_TABLE)
    elif 'student_number' not in columns:
        c.execute('SAVEPOINT migrate_student_signins')
        try:
            c.execute('CREATE TABLE exam_student_signin_new ' + SIGNIN_TABLE)
            c.execute('''INSERT INTO exam_student_signin_new
                         SELECT a.run_id, a.computer_id, a.student_id, s.student_number,
                                s.display_name, a.signed_in_at
                         FROM exam_student_signin a JOIN student_roster s ON s.id=a.student_id''')
            c.execute('DROP TABLE exam_student_signin')
            c.execute('ALTER TABLE exam_student_signin_new RENAME TO exam_student_signin')
        except Exception:
            c.execute('ROLLBACK TO migrate_student_signins')
            raise
        finally:
            c.execute('RELEASE migrate_student_signins')
