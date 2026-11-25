"""Workstation endpoint for signing a roster student into the current exam."""
from fastapi import Header, HTTPException, Request
from nicegui import run
from pydantic import BaseModel, Field, SecretStr, ValidationError

from backend.core import rate_limit
from backend.db.agent_credentials import authenticate_agent
from backend.db.student_signin import StudentNotOnRoster, sign_in_student
from backend.db.student_roster import validate_student_number


class StudentSignin(BaseModel):
    run_id: int = Field(gt=0, le=9223372036854775807)
    student_number: str = Field(max_length=64)
    password: SecretStr


async def student_sign_in(request: Request, authorization: str = Header(default='')):
    token = authorization.removeprefix('Bearer ') if authorization.startswith('Bearer ') else ''
    computer_id = await run.io_bound(authenticate_agent, token)
    if computer_id is None:
        raise HTTPException(401, 'Workstation credential not recognized.')
    try:
        sample = StudentSignin.model_validate_json(await request.body())
        number = validate_student_number(sample.student_number)
    except ValidationError:
        raise HTTPException(422, 'Enter a valid student number and password for the current exam.') from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    limit_key = f"student-signin-pc:{computer_id}"
    if rate_limit.retry_after(limit_key) > 0:
        raise HTTPException(429, 'Too many attempts. Wait a few minutes and try again.')
    rate_limit.record_failure(limit_key)
    try:
        student = await run.io_bound(sign_in_student, computer_id, sample.run_id,
                                     number, sample.password.get_secret_value())
    except StudentNotOnRoster:
        raise HTTPException(404, 'Student number not found on this exam roster. Check the number or ask your teacher.') from None
    except PermissionError as exc:
        raise HTTPException(409, str(exc)) from exc
    if student is None:
        raise HTTPException(401, 'Incorrect password. Try again.')
    rate_limit.record_success(limit_key)
    return {'student_signin': {'run_id': sample.run_id, 'student': student}}
