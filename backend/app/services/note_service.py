"""任务笔记的数据操作与内容校验（多笔记版本）。"""

import json
import logging

from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.config import settings
from app.models.note import TaskNote
from app.models.user_config import UserConfig

logger = logging.getLogger(__name__)

MAX_NOTE_BYTES = 1024 * 1024

# user_config 中存储笔记排序的 key 前缀
NOTE_SORT_KEY_PREFIX = "note_sort:"


class NoteLimitExceededError(Exception):
    pass


class NoteNotFoundError(Exception):
    pass


class NoteVersionConflictError(Exception):
    pass


def validate_note_content(content: str) -> None:
    if "\x00" in content:
        raise ValueError("笔记内容不能包含 NUL 字符")
    if len(content.encode("utf-8")) > MAX_NOTE_BYTES:
        raise OverflowError("笔记内容不能超过 1 MiB")


def get_notes(db: Session, task_id: str, user_no: int | None = None) -> list[TaskNote]:
    """获取任务的所有笔记，按排序顺序返回。

    排序优先级：用户个人排序(user_config) > 默认排序(task_note.sort_order)
    """
    notes = db.query(TaskNote).filter(TaskNote.task_id == task_id).all()
    if not notes:
        return []

    # 尝试获取用户个人排序
    sort_order = None
    if user_no is not None:
        sort_order = _get_user_note_sort(db, user_no, task_id)

    if sort_order:
        # 按用户自定义排序
        id_to_note = {str(n.id): n for n in notes}
        sorted_notes = []
        for note_id in sort_order:
            if note_id in id_to_note:
                sorted_notes.append(id_to_note.pop(note_id))
        # 追加未在排序列表中的新笔记（比如刚创建的）
        sorted_notes.extend(sorted(notes, key=lambda n: (n.sort_order, n.created_at)))
        # 去重（只保留首次出现的）
        seen = set()
        unique_notes = []
        for n in sorted_notes:
            if n.id not in seen:
                seen.add(n.id)
                unique_notes.append(n)
        return unique_notes

    # 默认排序：sort_order ASC, created_at ASC
    return sorted(notes, key=lambda n: (n.sort_order, n.created_at))


def create_note(db: Session, task_id: str, content: str, task_user_no: int | None = None) -> TaskNote:
    """创建新笔记。

    Args:
        task_user_no: 任务所有者的 user_no，用于在创建时自动扩展其排序列表
    """
    validate_note_content(content)

    # 检查笔记数量限制
    current_count = db.query(func.count(TaskNote.id)).filter(TaskNote.task_id == task_id).scalar() or 0
    if current_count >= settings.task.max_notes_per_task:
        raise NoteLimitExceededError(f"每个任务最多允许 {settings.task.max_notes_per_task} 篇笔记")

    # sort_order = 当前最大 sort_order + 1
    max_order = db.query(func.max(TaskNote.sort_order)).filter(TaskNote.task_id == task_id).scalar() or 0
    note = TaskNote(task_id=task_id, content=content, version=1, sort_order=max_order + 1)
    db.add(note)
    db.commit()
    db.refresh(note)

    # 如果任务所有者有自定义排序，把新笔记追加到末尾
    if task_user_no is not None:
        _append_to_user_sort(db, task_user_no, task_id, str(note.id))

    return note


def update_note(db: Session, note_id: int, content: str, version: int) -> TaskNote | None:
    """更新指定笔记。"""
    validate_note_content(content)
    result = db.execute(
        update(TaskNote)
        .where(TaskNote.id == note_id, TaskNote.version == version)
        .values(content=content, version=TaskNote.version + 1, updated_at=func.now())
    )
    if result.rowcount != 1:
        db.rollback()
        note = db.query(TaskNote).filter(TaskNote.id == note_id).first()
        if note is None:
            return None
        raise NoteVersionConflictError
    db.commit()
    return db.query(TaskNote).filter(TaskNote.id == note_id).first()


def delete_note(db: Session, note_id: int, version: int) -> bool:
    """删除指定笔记。"""
    deleted = (
        db.query(TaskNote)
        .filter(TaskNote.id == note_id, TaskNote.version == version)
        .delete(synchronize_session=False)
    )
    if deleted != 1:
        db.rollback()
        note = db.query(TaskNote).filter(TaskNote.id == note_id).first()
        if note is None:
            return False
        raise NoteVersionConflictError
    db.commit()
    return True


def get_note_by_id(db: Session, note_id: int) -> TaskNote | None:
    """按 ID 获取单篇笔记。"""
    return db.query(TaskNote).filter(TaskNote.id == note_id).first()


def save_note_sort_order(db: Session, user_no: int, task_id: str, task_user_no: int, note_ids: list[str]) -> None:
    """保存用户对某任务笔记的排序。

    - 始终更新 user_config（个人排序）
    - 如果是文档所有者，同时更新 task_note.sort_order（默认排序）
    """
    # 1. 保存个人排序到 user_config
    _set_user_note_sort(db, user_no, task_id, note_ids)

    # 2. 如果是文档所有者，更新默认排序
    if user_no == task_user_no:
        _update_default_sort_order(db, task_id, note_ids)


def _get_user_note_sort(db: Session, user_no: int, task_id: str) -> list[str] | None:
    """读取用户个人排序。"""
    key = f"{NOTE_SORT_KEY_PREFIX}{task_id}"
    config = db.query(UserConfig).filter(
        UserConfig.user_no == user_no,
        UserConfig.config_key == key,
    ).first()
    if not config or not config.config_value:
        return None
    try:
        return json.loads(config.config_value)
    except (json.JSONDecodeError, TypeError):
        return None


def _set_user_note_sort(db: Session, user_no: int, task_id: str, note_ids: list[str]) -> None:
    """写入用户个人排序到 user_config。"""
    key = f"{NOTE_SORT_KEY_PREFIX}{task_id}"
    value = json.dumps(note_ids)
    config = db.query(UserConfig).filter(
        UserConfig.user_no == user_no,
        UserConfig.config_key == key,
    ).first()
    if config:
        config.config_value = value
    else:
        config = UserConfig(user_no=user_no, config_key=key, config_value=value)
        db.add(config)
    db.commit()


def _append_to_user_sort(db: Session, user_no: int, task_id: str, note_id: str) -> None:
    """将新笔记追加到用户排序列表末尾。"""
    sort_order = _get_user_note_sort(db, user_no, task_id)
    if sort_order is not None:
        sort_order.append(note_id)
        _set_user_note_sort(db, user_no, task_id, sort_order)


def _update_default_sort_order(db: Session, task_id: str, note_ids: list[str]) -> None:
    """更新 task_note.sort_order（默认排序），按 note_ids 顺序赋值 0,1,2..."""
    for index, note_id_str in enumerate(note_ids):
        try:
            note_id = int(note_id_str)
        except (ValueError, TypeError):
            continue
        db.execute(
            update(TaskNote)
            .where(TaskNote.id == note_id, TaskNote.task_id == task_id)
            .values(sort_order=index)
        )
    db.commit()
