"""Bootstrap tests with mocked sessions. No application database access."""
import secrets
import unittest
from unittest.mock import Mock, patch

from app import database
from app.config import TopAccountConfig, SearchConfig, _resolve_env_vars, settings


class BootstrapTest(unittest.TestCase):
    def setUp(self):
        self.db = Mock()
        self.enterContext(patch.object(database, "SessionLocal", return_value=self.db))
        self.db.query.return_value.filter.return_value.first.return_value = None
        self.db.query.return_value.order_by.return_value.first.return_value = None
        self.config = TopAccountConfig()
        self.enterContext(patch.object(settings, "top_account", self.config))

    def test_missing_settings_are_empty(self):
        self.assertFalse(self.config.password)
        self.assertFalse(self.config.username)
        self.assertFalse(SearchConfig().api_key)
        with patch.dict("os.environ", {}, clear=True):
            for name in ("Y2W_TOP_PASSWORD", "Y2W_TOP_USERNAME", "Y2W_SEARCH_API_KEY"):
                self.assertEqual(_resolve_env_vars("$" + "{" + name + ":}"), "")

    def test_existing_admin_unchanged(self):
        self.db.query.return_value.filter.return_value.first.return_value = Mock(user_no=10001)
        database._init_top_account()
        self.db.add.assert_not_called()
        self.db.commit.assert_not_called()

    def test_no_placeholder_or_invalid_bootstrap(self):
        self.config.username = "owner"
        for value in ("", "your_top_password", "$" + "{Y2W_TOP_PASSWORD}", "x" * 11, "字" * 25):
            self.config.password = value
            with self.assertRaises(RuntimeError):
                database._init_top_account()
        self.db.add.assert_not_called()
        self.db.commit.assert_not_called()

    def test_explicit_initialization(self):
        self.config.username = "owner"
        self.config.password = secrets.token_urlsafe(24)
        with patch("app.services.auth_utils.hash_password", return_value="hashed") as hashed:
            database._init_top_account()
            hashed.assert_called_once_with(self.config.password)
        account = self.db.add.call_args.args[0]
        self.assertEqual(account.username, "owner")
        self.assertEqual(account.password_hash, "hashed")
        self.db.commit.assert_called_once()
