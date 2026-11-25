"""Private history, analytics, reports, snapshots and schedule editor APIs."""

from typing import Annotated
from fastapi import APIRouter, Depends, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictInt
from backend.api.staff_security import teacher, write_teacher
from backend.api.admin_routes import perform
from backend.api import teacher_data as data
from backend.db import database as db
from backend.db.schedule_editor_data import editor_choices
from backend.db.schedule_editor_save import save_editor_schedule
from backend.db.notifications import notification_status
from backend.db.application_policy import get_policy, save_policy
from backend.db.student_roster import add_student, delete_student, list_students, update_student
from backend.services.classroom_state import rooms, registry_lock
from backend.services.schedule_service import resume_schedule

router = APIRouter(prefix="/api/teacher")
T = Annotated[dict, Depends(teacher)]
W = Annotated[dict, Depends(write_teacher)]
StudentID = Annotated[int, Path(gt=0, le=9223372036854775807)]


class Policy(BaseModel):
    mode: str
    processes: list[str] = Field(max_length=1000)


class NotificationRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: StrictInt | None = Field(default=None, gt=0, le=9223372036854775807)


class StudentDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_number: str = Field(max_length=64)
    display_name: str = Field(max_length=100)


class StudentAccount(StudentDetails):
    password: SecretStr


class StudentEdit(StudentDetails):
    password: SecretStr | None = None


@router.get("/students")
async def students(actor: T, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return await perform(list_students, actor["id"])


@router.post("/students", status_code=201)
async def create_student(payload: StudentAccount, actor: W):
    student_id = await perform(
        add_student, actor["id"], payload.student_number, payload.display_name,
        payload.password.get_secret_value(),
    )
    return {"id": student_id}


@router.put('/students/{student_id}')
async def edit_student(student_id: StudentID, payload: StudentEdit, actor: W):
    await perform(update_student, actor['id'], student_id, payload.student_number,
                  payload.display_name, payload.password.get_secret_value() if payload.password else None)
    return {'ok': True}


@router.delete('/students/{student_id}')
async def remove_student(student_id: StudentID, actor: W):
    await perform(delete_student, actor['id'], student_id)
    return {'ok': True}


@router.get("/options")
async def options(actor: T):
    return await perform(data.options, actor)


@router.get("/history")
async def history(
    actor: T,
    computer_id: int | None = None,
    user_id: int | None = None,
    class_name: str = "",
    only_hits: bool = False,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return await perform(
        data.history, actor, computer_id, user_id, class_name, only_hits, limit, offset
    )


@router.get("/analytics")
async def analytics(
    actor: T,
    computer_id: int | None = None,
    user_id: int | None = None,
    start: str = "",
    end: str = "",
):
    from datetime import date

    try:
        if start:
            date.fromisoformat(start)
        if end:
            date.fromisoformat(end)
        if start and end and start > end:
            raise ValueError("End date must follow start date.")
    except ValueError as exc:
        from fastapi import HTTPException

        raise HTTPException(400, "Choose a valid date range.") from exc
    return await perform(data.analytics, actor, computer_id, user_id, start, end)


@router.get("/snapshots/{eid}")
async def snapshot(eid: int, actor: T):
    return await perform(data.snapshot, actor, eid)


@router.get("/reports")
async def reports(actor: T, student_number: str = ""):
    return await perform(data.owned, actor, db.list_runs, 200, student_number.strip() or None)


@router.get("/reports/{rid}")
async def report(rid: int, actor: T, student_number: str = ""):
    return await perform(data.report, actor, rid, student_number.strip() or None)


@router.get("/reports/{rid}/{kind}")
async def export(rid: int, kind: str, actor: T, student_number: str = ""):
    from backend.services.report_data import export_report

    content = await perform(data.owned, actor, export_report, rid, kind, student_number.strip() or None)
    return Response(
        content,
        media_type="application/pdf" if kind == "pdf" else "text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="exam-{rid}.{kind}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/schedules")
async def schedules(actor: T):
    rows = await perform(data.owned, actor, db.list_schedules)
    with registry_lock:
        for row in rows:
            if not row.get("group_id"):
                row["runtime_status"] = "needs_classroom"
                continue
            room = rooms.get(row.get("group_id"))
            if room and room.owner_id == actor["id"] and room.schedule_id == row["id"] and room.monitor:
                row["runtime_status"] = "running"
            elif room and room.owner_id == actor["id"] and room.suppressed_schedule == row["id"]:
                row["runtime_status"] = "paused"
            elif room and (room.monitor or room.stopping):
                row["runtime_status"] = "classroom_in_use"
            else:
                row["runtime_status"] = "scheduled" if row["is_active"] else "disabled"
    return rows


@router.get("/schedule-options")
async def schedule_options(actor: T, schedule_id: int | None = None):
    return await perform(data.owned, actor, editor_choices, schedule_id)


@router.post("/schedules")
async def create_schedule(payload: dict, actor: W):
    return {"id": await perform(data.owned, actor, save_editor_schedule, payload, actor["id"])}


@router.put("/schedules/{sid}")
async def edit_schedule(sid: int, payload: dict, actor: W):
    return {"id": await perform(data.owned, actor, save_editor_schedule, payload, actor["id"], sid)}


@router.delete("/schedules/{sid}")
async def delete_schedule(sid: int, actor: W):
    await perform(data.owned, actor, db.delete_schedule, sid)
    db.log_action("schedule.delete", user_id=actor["id"], entity="schedule", entity_id=sid)
    return {"ok": True}


@router.post("/schedules/{sid}/resume")
async def resume_scheduled_exam(sid: int, actor: W):
    await perform(data.owned, actor, resume_schedule, sid, actor["id"])
    return {"ok": True}


@router.get("/policy")
async def policy(actor: T):
    return await perform(get_policy, actor["id"])


@router.put("/policy")
async def edit_policy(payload: Policy, actor: W):
    await perform(save_policy, actor["id"], payload.mode, payload.processes)
    return {"ok": True}


@router.get("/notifications")
async def notifications(actor: T):
    return {
        "rows": await perform(data.owned, actor, db.list_notifications),
        "status": await perform(data.owned, actor, notification_status),
    }


@router.post("/notifications/read")
async def read_notifications(payload: NotificationRead, actor: W):
    if payload.id is None:
        await perform(data.owned, actor, db.mark_all_read)
    else:
        await perform(data.owned, actor, db.mark_read, payload.id)
    return {"ok": True}
