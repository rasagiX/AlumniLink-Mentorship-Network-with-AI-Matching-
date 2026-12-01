"""
LMS endpoints — full feature set.

Mentor:
  GET    /lms/cycles                               list my active cycles
  GET    /lms/cycles/{cycle_id}                    cycle detail + modules
  PATCH  /lms/cycles/{cycle_id}/roadmap            update programme roadmap
  POST   /lms/cycles/{cycle_id}/modules            add a week
  PUT    /lms/cycles/{cycle_id}/modules/{mod_id}   edit a week
  DELETE /lms/cycles/{cycle_id}/modules/{mod_id}   remove a week
  PATCH  /lms/cycles/{cycle_id}/modules/{mod_id}/recording  add/update recording URL
  PATCH  /lms/cycles/{cycle_id}/advance-week       move to next week

  GET    /lms/modules/{mod_id}/assignment          view student submission
  POST   /lms/modules/{mod_id}/grade               grade submission

Student:
  GET    /lms/my-cycles                            my active cycles
  GET    /lms/my-cycles/{cycle_id}                 cycle detail + modules + my submissions
  POST   /lms/modules/{mod_id}/submit              submit assignment
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_role
from app.core.config import settings
from app.core.email import emails
from app.core.storage import make_storage_key, storage
from app.db.session import get_db
from app.models.mentor import Mentor
from app.models.mentorship_cycle import Assignment, LMSModule, MentorshipCycle, ModuleFile
from app.models.user import User
from app.schemas.lms import (
    AdvanceWeekOut,
    AssignmentGrade,
    AssignmentOut,
    AssignmentSubmit,
    CycleRoadmapUpdate,
    LearningResource,
    LMSModuleCreate,
    LMSModuleOut,
    LMSModuleUpdate,
    MentorshipCycleOut,
    ModuleFileOut,
    RecordingUpdate,
)

router = APIRouter(prefix="/lms", tags=["lms"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _module_status(week: int, current: int) -> Literal["locked", "active", "completed"]:
    if week < current:
        return "completed"
    if week == current:
        return "active"
    return "locked"


def _resources_from_db(raw: Optional[str]) -> List[LearningResource]:
    """Deserialise JSON-encoded list of {label, url} stored in the Text column."""
    if not raw:
        return []
    try:
        items = json.loads(raw)
        return [LearningResource(**i) for i in items if "label" in i and "url" in i]
    except Exception:
        return []


def _resources_to_db(resources: Optional[List[LearningResource]]) -> Optional[str]:
    if resources is None:
        return None
    return json.dumps([r.model_dump() for r in resources])


def _build_module_out(
    module: LMSModule,
    current_week: int,
    assignment: Optional[Assignment] = None,
    files: Optional[list] = None,
) -> LMSModuleOut:
    # is_completed overrides the week-based status
    if module.is_completed:
        computed_status = "completed"
    else:
        computed_status = _module_status(module.week_number, current_week)

    return LMSModuleOut(
        id=module.id,
        cycle_id=module.cycle_id,
        week_number=module.week_number,
        title=module.title,
        objectives=module.objectives,
        learning_resources=_resources_from_db(module.learning_resources),
        assignment_prompt=module.assignment_prompt,
        live_class_url=module.live_class_url,
        recording_url=module.recording_url,
        recording_title=module.recording_title,
        is_published=module.is_published,
        is_completed=module.is_completed,
        status=computed_status,
        assignment=AssignmentOut.model_validate(assignment) if assignment else None,
        files=[ModuleFileOut.model_validate(f) for f in (files or [])],
    )


def _build_cycle_out(
    cycle: MentorshipCycle,
    db: Session,
    student_id: Optional[str] = None,
) -> MentorshipCycleOut:
    modules = (
        db.query(LMSModule)
        .filter(LMSModule.cycle_id == cycle.id)
        .order_by(LMSModule.week_number)
        .all()
    )
    module_outs = []
    for m in modules:
        assignment = None
        if student_id:
            assignment = (
                db.query(Assignment)
                .filter(Assignment.module_id == m.id, Assignment.student_id == student_id)
                .first()
            )
        files = db.query(ModuleFile).filter(ModuleFile.module_id == m.id).all()
        module_outs.append(_build_module_out(m, cycle.current_week, assignment, files))

    return MentorshipCycleOut(
        id=cycle.id,
        request_id=cycle.request_id,
        student_id=cycle.student_id,
        mentor_id=cycle.mentor_id,
        student_name=cycle.student_name,
        mentor_name=cycle.mentor_name,
        domain=cycle.domain,
        total_weeks=cycle.total_weeks,
        current_week=cycle.current_week,
        roadmap=cycle.roadmap,
        started_at=cycle.started_at,
        is_active=cycle.is_active,
        modules=module_outs,
    )


def _get_mentor_or_404(db: Session, mentor_user: User) -> Mentor:
    mentor = db.query(Mentor).filter(Mentor.user_id == mentor_user.id).first()
    if not mentor:
        raise HTTPException(status_code=404, detail="Mentor profile not found.")
    return mentor


def _get_mentor_cycle_or_404(db: Session, cycle_id: str, mentor: Mentor) -> MentorshipCycle:
    cycle = (
        db.query(MentorshipCycle)
        .filter(MentorshipCycle.id == cycle_id, MentorshipCycle.mentor_id == mentor.id)
        .first()
    )
    if not cycle:
        raise HTTPException(status_code=404, detail="Cycle not found.")
    return cycle


def _get_module_or_404(db: Session, module_id: str, cycle_id: str) -> LMSModule:
    module = (
        db.query(LMSModule)
        .filter(LMSModule.id == module_id, LMSModule.cycle_id == cycle_id)
        .first()
    )
    if not module:
        raise HTTPException(status_code=404, detail="Module not found.")
    return module


# ---------------------------------------------------------------------------
# Mentor — cycle list & roadmap
# ---------------------------------------------------------------------------

@router.get("/cycles", response_model=List[MentorshipCycleOut])
def list_mentor_cycles(
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    mentor = _get_mentor_or_404(db, mentor_user)
    cycles = (
        db.query(MentorshipCycle)
        .filter(MentorshipCycle.mentor_id == mentor.id, MentorshipCycle.is_active.is_(True))
        .order_by(MentorshipCycle.started_at.desc())
        .all()
    )
    # Pass each cycle's student_id so assignments are included per cycle
    return [_build_cycle_out(c, db, student_id=c.student_id) for c in cycles]


@router.get("/cycles/{cycle_id}", response_model=MentorshipCycleOut)
def get_mentor_cycle(
    cycle_id: str,
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    mentor = _get_mentor_or_404(db, mentor_user)
    cycle = _get_mentor_cycle_or_404(db, cycle_id, mentor)
    # Pass the cycle's student_id so assignments are included in the response
    return _build_cycle_out(cycle, db, student_id=cycle.student_id)


@router.patch("/cycles/{cycle_id}/roadmap", response_model=MentorshipCycleOut)
def update_roadmap(
    cycle_id: str,
    payload: CycleRoadmapUpdate,
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    """Mentor writes / updates the free-form programme roadmap."""
    mentor = _get_mentor_or_404(db, mentor_user)
    cycle = _get_mentor_cycle_or_404(db, cycle_id, mentor)
    cycle.roadmap = payload.roadmap
    db.commit()
    db.refresh(cycle)
    return _build_cycle_out(cycle, db)


# ---------------------------------------------------------------------------
# Mentor — module CRUD
# ---------------------------------------------------------------------------

@router.post(
    "/cycles/{cycle_id}/modules",
    response_model=LMSModuleOut,
    status_code=status.HTTP_201_CREATED,
)
def add_module(
    cycle_id: str,
    payload: LMSModuleCreate,
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    mentor = _get_mentor_or_404(db, mentor_user)
    cycle = _get_mentor_cycle_or_404(db, cycle_id, mentor)

    existing = (
        db.query(LMSModule)
        .filter(LMSModule.cycle_id == cycle_id, LMSModule.week_number == payload.week_number)
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Week {payload.week_number} already exists in this cycle.",
        )

    module = LMSModule(
        cycle_id=cycle_id,
        week_number=payload.week_number,
        title=payload.title,
        objectives=payload.objectives,
        learning_resources=_resources_to_db(payload.learning_resources),
        assignment_prompt=payload.assignment_prompt,
        live_class_url=payload.live_class_url,
        recording_url=payload.recording_url,
        recording_title=payload.recording_title,
        is_published=payload.is_published,
    )
    db.add(module)

    if payload.week_number > cycle.total_weeks:
        cycle.total_weeks = payload.week_number

    db.commit()
    db.refresh(module)
    return _build_module_out(module, cycle.current_week)


@router.put("/cycles/{cycle_id}/modules/{module_id}", response_model=LMSModuleOut)
def update_module(
    cycle_id: str,
    module_id: str,
    payload: LMSModuleUpdate,
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    mentor = _get_mentor_or_404(db, mentor_user)
    cycle = _get_mentor_cycle_or_404(db, cycle_id, mentor)
    module = _get_module_or_404(db, module_id, cycle_id)

    data = payload.model_dump(exclude_none=True)

    # Handle learning_resources separately (needs serialisation)
    if "learning_resources" in data:
        module.learning_resources = _resources_to_db(payload.learning_resources)
        del data["learning_resources"]

    for field, value in data.items():
        setattr(module, field, value)

    db.commit()
    db.refresh(module)
    return _build_module_out(module, cycle.current_week)


@router.delete("/cycles/{cycle_id}/modules/{module_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_module(
    cycle_id: str,
    module_id: str,
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    mentor = _get_mentor_or_404(db, mentor_user)
    cycle = _get_mentor_cycle_or_404(db, cycle_id, mentor)
    module = _get_module_or_404(db, module_id, cycle_id)

    db.query(Assignment).filter(Assignment.module_id == module_id).delete()
    db.delete(module)

    remaining = (
        db.query(LMSModule)
        .filter(LMSModule.cycle_id == cycle_id)
        .order_by(LMSModule.week_number.desc())
        .first()
    )
    cycle.total_weeks = remaining.week_number if remaining else 0
    db.commit()


@router.patch("/cycles/{cycle_id}/modules/{module_id}/recording", response_model=LMSModuleOut)
def update_recording(
    cycle_id: str,
    module_id: str,
    payload: RecordingUpdate,
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    """Mentor adds or updates the session recording URL for a module."""
    mentor = _get_mentor_or_404(db, mentor_user)
    cycle = _get_mentor_cycle_or_404(db, cycle_id, mentor)
    module = _get_module_or_404(db, module_id, cycle_id)

    module.recording_url = payload.recording_url
    module.recording_title = payload.recording_title
    db.commit()
    db.refresh(module)
    return _build_module_out(module, cycle.current_week)


@router.patch("/cycles/{cycle_id}/advance-week", response_model=AdvanceWeekOut)
def advance_week(
    cycle_id: str,
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    mentor = _get_mentor_or_404(db, mentor_user)
    cycle = _get_mentor_cycle_or_404(db, cycle_id, mentor)

    if cycle.current_week >= cycle.total_weeks:
        raise HTTPException(status_code=409, detail="Already on the final week.")

    cycle.current_week += 1
    db.commit()
    return AdvanceWeekOut(
        current_week=cycle.current_week,
        total_weeks=cycle.total_weeks,
        message=f"Advanced to week {cycle.current_week}.",
    )


# ---------------------------------------------------------------------------
# Mentor — grading
# ---------------------------------------------------------------------------

@router.post("/cycles/{cycle_id}/modules/{module_id}/materials")
async def upload_module_material(
    cycle_id: str,
    module_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    """Upload a PDF material for a module. Stored in R2 (or local fallback)."""
    mentor = _get_mentor_or_404(db, mentor_user)
    cycle = _get_mentor_cycle_or_404(db, cycle_id, mentor)
    _get_module_or_404(db, module_id, cycle_id)

    safe_name = Path(file.filename or "material.pdf").name
    if file.content_type != "application/pdf" and not safe_name.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Only PDF files are accepted.")

    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="PDF must be 50 MB or smaller.")

    key = make_storage_key(cycle_id, module_id, safe_name)
    storage.upload_sync(content, key, "application/pdf")

    mf = ModuleFile(
        module_id=module_id,
        cycle_id=cycle_id,
        uploader_id=mentor_user.id,
        original_name=safe_name,
        storage_key=key,
        content_type="application/pdf",
        size_bytes=len(content),
        is_downloadable=True,
    )
    db.add(mf)
    db.commit()
    db.refresh(mf)
    return ModuleFileOut.model_validate(mf)


@router.delete("/files/{file_id}", status_code=204)
def delete_module_file(
    file_id: str,
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    """Delete a file from a module."""
    mentor = _get_mentor_or_404(db, mentor_user)
    mf = db.query(ModuleFile).filter(ModuleFile.id == file_id).first()
    if not mf:
        raise HTTPException(status_code=404, detail="File not found.")
    # Check ownership via cycle
    cycle = db.query(MentorshipCycle).filter(
        MentorshipCycle.id == mf.cycle_id, MentorshipCycle.mentor_id == mentor.id
    ).first()
    if not cycle:
        raise HTTPException(status_code=403, detail="Not your file.")
    try:
        storage.delete_sync(mf.storage_key)
    except Exception:
        pass  # don't fail if R2 delete errors; row is removed anyway
    db.delete(mf)
    db.commit()


@router.get("/files/{storage_key:path}")
def download_module_file(
    storage_key: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Serve a file to portal users.
    - Generates a presigned R2 URL (or serves local file).
    - The file is NOT publicly accessible without authentication.
    - Mentors always have access; students only if enrolled in the cycle.
    """
    mf = db.query(ModuleFile).filter(ModuleFile.storage_key == storage_key).first()
    if not mf:
        raise HTTPException(status_code=404, detail="File not found.")

    # Access check
    if current_user.role == "mentor":
        mentor = db.query(Mentor).filter(Mentor.user_id == current_user.id).first()
        if not mentor:
            raise HTTPException(status_code=403, detail="Access denied.")
        cycle = db.query(MentorshipCycle).filter(
            MentorshipCycle.id == mf.cycle_id, MentorshipCycle.mentor_id == mentor.id
        ).first()
        if not cycle:
            raise HTTPException(status_code=403, detail="Not your cycle.")
    else:
        # student / senior
        cycle = db.query(MentorshipCycle).filter(
            MentorshipCycle.id == mf.cycle_id, MentorshipCycle.student_id == current_user.id
        ).first()
        if not cycle:
            raise HTTPException(status_code=403, detail="Not enrolled in this cycle.")

    from fastapi.responses import RedirectResponse
    url = storage.download_url(mf.storage_key, mf.original_name)

    if settings.r2_enabled:
        # R2: redirect to presigned URL (browser downloads from R2 directly)
        return RedirectResponse(url=url, status_code=302)
    else:
        # Local: serve the file directly
        local_path = Path(settings.UPLOAD_DIR) / "r2_local" / storage_key
        if not local_path.is_file():
            raise HTTPException(status_code=404, detail="File not found on disk.")
        return FileResponse(
            local_path,
            media_type="application/pdf",
            filename=mf.original_name,
        )


# ---------------------------------------------------------------------------
# Mentor — mark module as completed / uncompleted
# ---------------------------------------------------------------------------

@router.patch("/cycles/{cycle_id}/modules/{module_id}/complete", response_model=LMSModuleOut)
def complete_module(
    cycle_id: str,
    module_id: str,
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    """Mentor marks a module as completed. Immediately reflected on student portal."""
    mentor = _get_mentor_or_404(db, mentor_user)
    cycle = _get_mentor_cycle_or_404(db, cycle_id, mentor)
    module = _get_module_or_404(db, module_id, cycle_id)
    module.is_completed = True
    db.commit()
    db.refresh(module)
    files = db.query(ModuleFile).filter(ModuleFile.module_id == module_id).all()
    assignment = db.query(Assignment).filter(Assignment.module_id == module_id, Assignment.student_id == cycle.student_id).first()
    return _build_module_out(module, cycle.current_week, assignment, files)


@router.patch("/cycles/{cycle_id}/modules/{module_id}/reopen", response_model=LMSModuleOut)
def reopen_module(
    cycle_id: str,
    module_id: str,
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    """Mentor reopens a previously completed module."""
    mentor = _get_mentor_or_404(db, mentor_user)
    cycle = _get_mentor_cycle_or_404(db, cycle_id, mentor)
    module = _get_module_or_404(db, module_id, cycle_id)
    module.is_completed = False
    db.commit()
    db.refresh(module)
    files = db.query(ModuleFile).filter(ModuleFile.module_id == module_id).all()
    assignment = db.query(Assignment).filter(Assignment.module_id == module_id, Assignment.student_id == cycle.student_id).first()
    return _build_module_out(module, cycle.current_week, assignment, files)

@router.get("/modules/{module_id}/assignment", response_model=Optional[AssignmentOut])
def get_module_assignment(
    module_id: str,
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    mentor = _get_mentor_or_404(db, mentor_user)
    module = db.query(LMSModule).filter(LMSModule.id == module_id).first()
    if not module:
        raise HTTPException(status_code=404, detail="Module not found.")
    cycle = (
        db.query(MentorshipCycle)
        .filter(MentorshipCycle.id == module.cycle_id, MentorshipCycle.mentor_id == mentor.id)
        .first()
    )
    if not cycle:
        raise HTTPException(status_code=403, detail="Not your cycle.")
    assignment = db.query(Assignment).filter(Assignment.module_id == module_id).first()
    return AssignmentOut.model_validate(assignment) if assignment else None


@router.post("/modules/{module_id}/grade", response_model=AssignmentOut)
def grade_assignment(
    module_id: str,
    payload: AssignmentGrade,
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    mentor = _get_mentor_or_404(db, mentor_user)
    module = db.query(LMSModule).filter(LMSModule.id == module_id).first()
    if not module:
        raise HTTPException(status_code=404, detail="Module not found.")
    cycle = (
        db.query(MentorshipCycle)
        .filter(MentorshipCycle.id == module.cycle_id, MentorshipCycle.mentor_id == mentor.id)
        .first()
    )
    if not cycle:
        raise HTTPException(status_code=403, detail="Not your cycle.")
    assignment = db.query(Assignment).filter(Assignment.module_id == module_id).first()
    if not assignment:
        raise HTTPException(status_code=404, detail="No submission found for this module.")

    assignment.grade = payload.grade
    assignment.feedback = payload.feedback
    assignment.graded_at = datetime.now(tz=timezone.utc)
    db.commit()
    db.refresh(assignment)
    return AssignmentOut.model_validate(assignment)


# ---------------------------------------------------------------------------
# Student — cycles, modules, submissions
# ---------------------------------------------------------------------------

@router.get("/my-cycles", response_model=List[MentorshipCycleOut])
def list_student_cycles(
    db: Session = Depends(get_db),
    student: User = Depends(require_role("student", "senior")),
):
    cycles = (
        db.query(MentorshipCycle)
        .filter(MentorshipCycle.student_id == student.id, MentorshipCycle.is_active.is_(True))
        .order_by(MentorshipCycle.started_at.desc())
        .all()
    )
    return [_build_cycle_out(c, db, student_id=student.id) for c in cycles]


@router.get("/my-cycles/{cycle_id}", response_model=MentorshipCycleOut)
def get_student_cycle(
    cycle_id: str,
    db: Session = Depends(get_db),
    student: User = Depends(require_role("student", "senior")),
):
    cycle = (
        db.query(MentorshipCycle)
        .filter(MentorshipCycle.id == cycle_id, MentorshipCycle.student_id == student.id)
        .first()
    )
    if not cycle:
        raise HTTPException(status_code=404, detail="Cycle not found.")
    return _build_cycle_out(cycle, db, student_id=student.id)


@router.post(
    "/modules/{module_id}/submit",
    response_model=AssignmentOut,
    status_code=status.HTTP_201_CREATED,
)
async def submit_assignment(
    module_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    student: User = Depends(require_role("student", "senior")),
):
    """Student uploads their assignment PDF for a module."""
    module = db.query(LMSModule).filter(LMSModule.id == module_id).first()
    if not module:
        raise HTTPException(status_code=404, detail="Module not found.")

    cycle = (
        db.query(MentorshipCycle)
        .filter(MentorshipCycle.id == module.cycle_id, MentorshipCycle.student_id == student.id)
        .first()
    )
    if not cycle:
        raise HTTPException(status_code=403, detail="You are not enrolled in this cycle.")
    if not module.is_published:
        raise HTTPException(status_code=403, detail="This module is not yet published by the mentor.")

    # Validate PDF
    safe_name = Path(file.filename or "assignment.pdf").name
    if not safe_name.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Only PDF files are accepted.")
    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File must be 50 MB or smaller.")

    # Store in R2 / local
    key = make_storage_key(cycle.id, module_id, f"assignment_{student.id}_{safe_name}")
    storage.upload_sync(content, key, "application/pdf")

    assignment = (
        db.query(Assignment)
        .filter(Assignment.module_id == module_id, Assignment.student_id == student.id)
        .first()
    )
    if assignment:
        # Delete old file if it exists
        if assignment.storage_key:
            try:
                storage.delete_sync(assignment.storage_key)
            except Exception:
                pass
        assignment.submitted_file_name = safe_name
        assignment.storage_key = key
        assignment.grade = None
        assignment.feedback = None
        assignment.graded_at = None
    else:
        assignment = Assignment(
            module_id=module_id,
            student_id=student.id,
            submitted_file_name=safe_name,
            storage_key=key,
        )
        db.add(assignment)

    db.commit()
    db.refresh(assignment)
    return AssignmentOut.model_validate(assignment)


@router.get("/assignments/{assignment_id}/download")
def download_assignment(
    assignment_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Mentor (or the submitting student) can download the submitted assignment file.
    Redirects to a presigned R2 URL or serves from local disk.
    """
    assignment = db.query(Assignment).filter(Assignment.id == assignment_id).first()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found.")

    if not assignment.storage_key:
        raise HTTPException(status_code=404, detail="No file was uploaded for this assignment.")

    # Access check: mentor who owns the cycle, or the student who submitted
    if current_user.role in ("mentor",):
        mentor = db.query(Mentor).filter(Mentor.user_id == current_user.id).first()
        if not mentor:
            raise HTTPException(status_code=403, detail="Access denied.")
        module = db.query(LMSModule).filter(LMSModule.id == assignment.module_id).first()
        cycle = db.query(MentorshipCycle).filter(
            MentorshipCycle.id == module.cycle_id, MentorshipCycle.mentor_id == mentor.id
        ).first()
        if not cycle:
            raise HTTPException(status_code=403, detail="Not your cycle.")
    else:
        # student / senior: can only download their own
        if assignment.student_id != current_user.id:
            raise HTTPException(status_code=403, detail="Access denied.")

    from fastapi.responses import RedirectResponse
    url = storage.download_url(assignment.storage_key, assignment.submitted_file_name)

    if settings.r2_enabled:
        return RedirectResponse(url=url, status_code=302)
    else:
        local_path = Path(settings.UPLOAD_DIR) / "r2_local" / assignment.storage_key
        if not local_path.is_file():
            raise HTTPException(status_code=404, detail="File not found on disk.")
        return FileResponse(local_path, media_type="application/pdf", filename=assignment.submitted_file_name)


# ---------------------------------------------------------------------------
# Mentor — end cycle + generate certificate
# ---------------------------------------------------------------------------

class CycleEndOut(BaseModel):
    cycle_id: str
    certificate_id: str
    message: str

    class Config:
        from_attributes = True


@router.patch("/cycles/{cycle_id}/end")
def end_cycle(
    cycle_id: str,
    db: Session = Depends(get_db),
    mentor_user: User = Depends(require_role("mentor")),
):
    """
    Mentor marks the cycle as complete.
    - Sets is_active = False
    - Generates a PDF certificate and stores it
    - Returns the certificate download URL
    """
    from datetime import date
    from app.core.certificate import generate_certificate
    from app.models.mentorship_cycle import Certificate

    mentor = _get_mentor_or_404(db, mentor_user)
    cycle  = _get_mentor_cycle_or_404(db, cycle_id, mentor)

    # Check if certificate already exists
    existing = db.query(Certificate).filter(Certificate.cycle_id == cycle_id).first()
    if existing:
        url = storage.download_url(existing.storage_key, f"certificate_{cycle_id}.pdf")
        return {
            "cycle_id": cycle_id,
            "certificate_id": existing.id,
            "download_url": url,
            "message": "Cycle already ended. Certificate already issued.",
        }

    # Mark cycle inactive
    cycle.is_active = False
    db.commit()

    # Generate PDF
    pdf_bytes = generate_certificate(
        student_name=cycle.student_name,
        mentor_name=cycle.mentor_name,
        domain=cycle.domain or "Mentorship",
        total_weeks=cycle.total_weeks,
        completion_date=date.today(),
    )

    # Store PDF
    import uuid as _uuid
    key = f"certificates/{cycle_id}/{_uuid.uuid4().hex[:8]}_certificate.pdf"
    storage.upload_sync(pdf_bytes, key, "application/pdf")

    # Save record
    cert = Certificate(
        cycle_id=cycle_id,
        student_id=cycle.student_id,
        mentor_id=cycle.mentor_id,
        student_name=cycle.student_name,
        mentor_name=cycle.mentor_name,
        domain=cycle.domain,
        total_weeks=cycle.total_weeks,
        storage_key=key,
    )
    db.add(cert)
    db.commit()
    db.refresh(cert)

    url = storage.download_url(cert.storage_key, f"certificate_{cycle_id}.pdf")

    # Notify both student and mentor by email
    student_user = db.query(User).filter(User.id == cycle.student_id).first()
    mentor_user  = db.query(User).filter(User.id == cycle.mentor_id).first()
    # mentor_id on cycle is the Mentor roster id — look up via Mentor model
    from app.models.mentor import Mentor as MentorModel
    mentor_roster = db.query(MentorModel).filter(MentorModel.id == cycle.mentor_id).first()
    if mentor_roster and mentor_roster.user_id:
        mentor_user = db.query(User).filter(User.id == mentor_roster.user_id).first()

    emails.cycle_ended(
        student_email=student_user.email if student_user else "",
        student_name=cycle.student_name,
        mentor_email=mentor_user.email if mentor_user else "",
        mentor_name=cycle.mentor_name,
        domain=cycle.domain or "Mentorship",
        total_weeks=cycle.total_weeks,
        certificate_url=url,
    )

    return {
        "cycle_id": cycle_id,
        "certificate_id": cert.id,
        "download_url": url,
        "message": f"Cycle ended successfully. Certificate issued for {cycle.student_name}.",
    }


@router.get("/cycles/{cycle_id}/certificate")
def get_certificate(
    cycle_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Download the completion certificate for a cycle.
    Accessible by the cycle's student, mentor, or admin.
    """
    from app.models.mentorship_cycle import Certificate
    from fastapi.responses import RedirectResponse

    cert = db.query(Certificate).filter(Certificate.cycle_id == cycle_id).first()
    if not cert:
        raise HTTPException(status_code=404, detail="No certificate found for this cycle.")

    # Access check
    is_admin  = current_user.role == "admin"
    is_student = cert.student_id == current_user.id
    is_mentor  = False
    if current_user.role == "mentor":
        mentor = db.query(Mentor).filter(Mentor.user_id == current_user.id).first()
        is_mentor = mentor and mentor.id == cert.mentor_id

    if not (is_admin or is_student or is_mentor):
        raise HTTPException(status_code=403, detail="Access denied.")

    filename = f"AlumniLink_Certificate_{cert.student_name.replace(' ', '_')}.pdf"
    url = storage.download_url(cert.storage_key, filename)

    if settings.r2_enabled or settings.supabase_storage_enabled:
        return RedirectResponse(url=url, status_code=302)
    else:
        local_path = Path(settings.UPLOAD_DIR) / "r2_local" / cert.storage_key
        if not local_path.is_file():
            raise HTTPException(status_code=404, detail="Certificate file not found.")
        return FileResponse(local_path, media_type="application/pdf", filename=filename)
