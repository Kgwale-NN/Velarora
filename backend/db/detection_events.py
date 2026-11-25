"""Detection events operations."""
from __future__ import annotations
from typing import Optional
from backend.db._core import _conn, _now
from backend.db.student_signin import signed_in_student
from backend.db.teacher_scope import owner_id


def list_classes() -> list[dict]:
    c = _conn()
    return [dict(r) for r in c.execute(
        "SELECT * FROM detection_class WHERE (? IS NULL OR id IN (SELECT class_id FROM model_class) "
        "OR id IN (SELECT n.class_id FROM notification n JOIN detection_event e ON e.id=n.event_id "
        "JOIN monitoring_run r ON r.id=e.run_id WHERE r.started_by=?) "
        "OR id IN (SELECT d.class_id FROM detection d JOIN detection_event e ON e.id=d.event_id "
        "JOIN monitoring_run r ON r.id=e.run_id WHERE r.started_by=?)) ORDER BY name",
        (owner_id(),owner_id(),owner_id())
    ).fetchall()]


def get_class_by_model_index(model_id: int, class_index: int) -> Optional[dict]:
    c = _conn()
    row = c.execute("""
        SELECT dc.*
        FROM   model_class mc
        JOIN   detection_class dc ON dc.id = mc.class_id
        WHERE  mc.model_id = ? AND mc.class_index = ?
    """, (model_id, class_index)).fetchone()
    return dict(row) if row else None


def insert_event(
    computer_id:      int,
    dets:             list[dict],
    user_id:          Optional[int]   = None,
    os_username: Optional[str]   = None,
    frame_bytes:      Optional[bytes] = None,
    model_id:         Optional[int]   = None,
    run_id:           Optional[int]   = None,
    _commit:          bool            = True,
    foreground_app: Optional[str] = None,
    had_detection: Optional[bool] = None,
) -> int:
    """
    Write one detection_event row + one detection row per bounding box.
    Always called — even when dets is empty (had_detection = 0).

    Pass _commit=False from a batching caller to coalesce many events into a
    single transaction (one fsync). The caller must call conn.commit()
    afterwards — all inserts up to that point share one WAL transaction.
    """
    c = _conn()
    student = signed_in_student(run_id, computer_id) if run_id is not None else None
    cur = c.execute(
        "INSERT INTO detection_event "
        "(computer_id, user_id, model_id, run_id, os_username, detected_at, frame_blob, had_detection, "
        "foreground_app, student_number, student_name) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (computer_id, user_id, model_id, run_id, os_username, _now(),
         frame_bytes, int(bool(dets) if had_detection is None else had_detection), foreground_app,
         student['student_number'] if student else None, student['display_name'] if student else None),
    )
    event_id = cur.lastrowid
    for d in dets:
        if model_id is None:
            continue
        cls_row = c.execute(
            "SELECT mc.class_id FROM model_class mc "
            "WHERE mc.model_id = ? AND mc.class_index = ?",
            (model_id, d["class_id"]),
        ).fetchone()
        if cls_row is None:
            continue
        c.execute(
            "INSERT INTO detection "
            "(event_id, class_id, confidence, box_x1, box_y1, box_x2, box_y2) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (event_id, cls_row[0], d["conf"], *d["box"]),
        )
    if _commit:
        c.commit()
    return event_id
