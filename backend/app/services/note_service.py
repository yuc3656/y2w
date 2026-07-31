"""任务笔记的数据操作与内容校验。"""

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.note import TaskNote

MAX_NOTE_BYTES = 1024 * 1024


class NoteAlreadyExistsError(Exception):
    pass


class NoteVersionConflictError(Exception):
    pass


def validate_note_content(content: str) -> None:
    if "\x00" in content:
        raise ValueError("笔记内容不能包含 NUL 字符")
    if len(content.encode("utf-8")) > MAX_NOTE_BYTES:
        raise OverflowError("笔记内容不能超过 1 MiB")


def get_note(db: Session, task_id: str) -> TaskNote | None:
    return db.query(TaskNote).filter(TaskNote.task_id == task_id).first()


def create_note(db: Session, task_id: str, content: str) -> TaskNote:
    validate_note_content(content)
    note = TaskNote(task_id=task_id, content=content, version=1)
    db.add(note)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise NoteAlreadyExistsError from exc
    db.refresh(note)
    return note


def update_note(db: Session, task_id: str, content: str, version: int) -> TaskNote | None:
    validate_note_content(content)
    result = db.execute(
        update(TaskNote)
        .where(TaskNote.task_id == task_id, TaskNote.version == version)
        .values(content=content, version=TaskNote.version + 1, updated_at=func.now())
    )
    if result.rowcount != 1:
        db.rollback()
        if get_note(db, task_id) is None:
            return None
        raise NoteVersionConflictError
    db.commit()
    return get_note(db, task_id)


def delete_note(db: Session, task_id: str, version: int) -> bool:
    deleted = (
        db.query(TaskNote)
        .filter(TaskNote.task_id == task_id, TaskNote.version == version)
        .delete(synchronize_session=False)
    )
    if deleted != 1:
        db.rollback()
        if get_note(db, task_id) is None:
            return False
        raise NoteVersionConflictError
    db.commit()
    return True
