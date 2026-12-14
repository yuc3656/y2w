"""离线列表回归。在 backend 下执行 python -m unittest discover -s tests。"""

import asyncio
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from sqlalchemy import create_engine, event
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.models import (
    Base, DocItem, FeedbackMessage, FeedbackReadState, SysUser, TaskStatus,
    TranscribeTask, UserFeedback, UserType,
)
from app.routers.task_router import list_tasks
from app.services import document_search_service as search
from app.services import feedback_service as feedback
from app.services.agent import agent_tools
from app.services.agent.tool_registry import ToolContext, get_registry


@compiles(MEDIUMTEXT, "sqlite")
def compile_text(*args, **kwargs):
    return "TEXT"


class ListTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        models = [SysUser, UserFeedback, FeedbackMessage, FeedbackReadState, TranscribeTask, DocItem]
        Base.metadata.create_all(engine, tables=[model.__table__ for model in models])
        self.sessions = sessionmaker(bind=engine, expire_on_commit=False)
        self.db = self.sessions()
        self.addCleanup(self.db.close)
        self.user = SysUser(id=1, user_no=101, username="owner", user_type=UserType.USER)
        self.admin = SysUser(id=2, user_no=102, username="staff", user_type=UserType.ADMIN)
        self.db.add_all([self.user, self.admin])
        self.db.commit()

    def seed_feedback(self):
        for i in range(1, 22):
            self.db.add(UserFeedback(
                id=i, user_no=101 if i <= 20 else 103, feedback_no=f"FB{i:02}",
                category="bug", title=f"标题{i:02}", related_task_id=f"task-{i:02}",
                status="WAITING_USER" if i == 1 else "WAITING_ADMIN",
                last_message_at=datetime(2026, 1, 1) + timedelta(minutes=i),
            ))
        for i, fid, sender in [(1, 1, 102), (2, 1, 102), (3, 1, 101), (4, 21, 102)]:
            self.db.add(FeedbackMessage(
                id=i, feedback_id=fid, sender_user_no=sender,
                sender_type="ADMIN" if sender == 102 else "USER", content="回复",
            ))
        self.db.add(FeedbackReadState(id=1, feedback_id=1, user_no=101, last_read_message_id=1))
        self.db.commit()

    def test_feedback_list_unread_counts_and_query_budget(self):
        self.assertEqual(feedback.list_feedback_for_user(self.db, self.user)["items"], [])
        self.seed_feedback()
        queries = []
        event.listen(self.db.get_bind(), "before_cursor_execute", lambda *args: queries.append(args[2]))
        result = feedback.list_feedback_for_user(self.db, self.user)
        self.assertLessEqual(len(queries), 3)
        self.assertEqual(result["total"], 20)
        self.assertEqual([r["feedback_no"] for r in result["items"]], [f"FB{i:02}" for i in range(20, 0, -1)])
        self.assertEqual([r["unread_count"] for r in result["items"]], [0] * 19 + [1])
        self.assertEqual(feedback.total_unread_count(self.db, self.user), 1)
        self.assertEqual(feedback.unread_count(self.db, self.db.get(UserFeedback, 1), self.user), 1)

    def test_feedback_filters_and_staff(self):
        self.seed_feedback()
        for keyword in ["标题01", "FB01", "task-01"]:
            result = feedback.list_feedback_for_user(self.db, self.user, keyword=keyword)
            self.assertEqual([r["feedback_no"] for r in result["items"]], ["FB01"])
        result = feedback.list_feedback_for_user(self.db, self.admin, keyword="101", status="WAITING_USER")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["user_username"], "owner")
        self.assertEqual(result["items"][0]["unread_count"], 1)
        self.assertEqual(feedback.total_unread_count(self.db, self.admin), 1)
        self.assertEqual(feedback.list_feedback_for_user(self.db, self.user, keyword="FB21")["total"], 0)

    def test_agent_unread_filter_precedes_limit(self):
        self.seed_feedback()
        ctx = ToolContext(session_factory=self.sessions, user=self.user)
        spec = get_registry()["query_my_feedback"]
        result = spec.handler(ctx, agent_tools.QueryFeedbackArgs(unread_only=True, limit=5))
        self.assertTrue(result.ok)
        self.assertEqual([r["feedback_no"] for r in result.card["items"]], ["FB01"])
        self.assertEqual(result.card["unread_total"], 1)

    def seed_tasks(self):
        self.db.add_all([
            TranscribeTask(id=i, task_id=f"t{i}", user_no=101, status=TaskStatus.COMPLETED,
                           created_at=datetime(2026, 1, 1), original_filename="a.wav", file_path="a.wav")
            for i in range(1, 61)
        ])
        self.db.commit()

    def test_task_pages_break_timestamp_ties_by_id(self):
        self.seed_tasks()
        pages = [asyncio.run(list_tasks(None, p, 20, self.user, self.db)) for p in (1, 2, 3)]
        self.assertEqual([t["id"] for page in pages for t in page["items"]], list(range(60, 0, -1)))

    def test_search_window_cutoff_and_keyword_fallback(self):
        self.seed_tasks()
        hits = [dict(result_type="task", task_id=f"t{i}", _rankingScore=1 / i) for i in range(1, 61)]
        index = Mock()

        def query(keyword, params):
            size = params["hitsPerPage"]
            start = (params["page"] - 1) * size
            return {"hits": hits[start:start + size], "totalHits": len(hits)}

        index.search.side_effect = query
        with (
            patch.object(search, "get_search_client") as client,
            patch.object(search.embedding_service, "embed_query", return_value=[1.0]) as embed,
            patch.multiple(search.settings.search, hybrid_enabled=True, hybrid_candidates=50, hybrid_score_cutoff=0.0),
        ):
            client.return_value.index.return_value = index
            pages = [search.search_documents(self.db, "test", self.user, p, 20) for p in (1, 2, 3, 4)]
            self.assertEqual([p["total"] for p in pages], [50] * 4)
            self.assertEqual([len(p["items"]) for p in pages], [20, 20, 10, 0])
            self.assertEqual([t["task_id"] for p in pages for t in p["items"]], [f"t{i}" for i in range(1, 51)])
            search.settings.search.hybrid_score_cutoff = 0.5
            self.assertEqual(search.search_documents(self.db, "test", self.user)["total"], 2)
            embed.return_value = None
            page = search.search_documents(self.db, "test", self.user, 3, 20)
            self.assertEqual((page["total"], page["items"][0]["task_id"]), (60, "t41"))
            self.assertNotIn("hybrid", index.search.call_args.args[1])
