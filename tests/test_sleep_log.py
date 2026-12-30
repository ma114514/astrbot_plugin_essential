"""早晚安持久化、并发和时间边界测试。文件均写入临时目录。"""

import asyncio
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from astrbot_plugin_essential import main, sleep_log
from astrbot_plugin_essential.sleep_log import BEIJING, FILE_NAME

GROUP = "qq:GroupMessage:11"
OTHER = "qq:GroupMessage:12"
PRIVATE = "qq:FriendMessage:11"


def event(text, user="23", session=GROUP):
    return SimpleNamespace(
        unified_msg_origin=session,
        message_str=text,
        message_obj=SimpleNamespace(sender=SimpleNamespace(user_id=user, nickname="测试成员")),
        get_group_id=lambda: session.rsplit(":", 1)[1] if ":GroupMessage:" in session else "",
    )


class Records(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.path = root / "data" / FILE_NAME
        self.enterContext(patch.dict(os.environ, {"ASTRBOT_ROOT": str(root)}))
        self.now = datetime(2026, 12, 31, 23, 27, tzinfo=BEIJING)
        self.enterContext(patch.object(sleep_log, "now_beijing", side_effect=lambda: self.now))
        self.plugin = self.create()

    def create(self):
        return main.Main(Mock(), {"blocked_qq_ids": "", "food_menu": ""})

    def load(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    async def greet(self, text, user="23", session=GROUP, *, plugin=None):
        result = await (plugin or self.plugin).good_morning(event(text, user, session))
        self.assertFalse(result.use_t2i_)
        return result.chain[0].text

    async def test_late_night_cross_year_reload_then_morning_exactly_once(self):
        self.assertIn("第 1 个", await self.greet("晚安"))
        self.assertEqual(list(self.load()), [GROUP])
        self.assertEqual(
            self.load()[GROUP]["23"]["daily"],
            {"night_time": "2026-12-31 23:27:00", "morning_time": ""},
        )
        self.now = datetime(2027, 1, 1, 7, 39, 53, tzinfo=BEIJING)
        self.plugin = self.create()
        morning = await self.greet("早安")
        self.assertIn("8小时12分", morning)
        self.assertEqual(
            self.load()[GROUP]["23"]["daily"],
            {"morning_time": "2027-01-01 07:39:53", "night_time": ""},
        )
        self.now += timedelta(minutes=30)
        self.assertNotIn("睡了", await self.greet("早安", plugin=self.create()))
        self.now += timedelta(hours=1)
        self.assertNotIn("睡了", await self.greet("早安"))

    async def test_no_night_no_sleep_duration(self):
        text = await self.greet("早安")
        self.assertIn("早安", text)
        self.assertNotIn("睡了", text)
        self.assertNotIn("小时", text)
        self.assertNotIn(" 。", text)

    async def test_current_records_preserved_and_settled_night_not_reused(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            GROUP: {
                "23": {
                    "daily": {
                        "night_time": "2026-12-30 22:00:00",
                        "morning_time": "2026-12-31 05:00:00",
                    }
                },
                "24": {"daily": {"night_time": "2026-12-31 14:01:00", "morning_time": ""}},
            },
            OTHER: {"23": {"daily": {"night_time": "2026-12-31 16:00:00", "morning_time": ""}}},
        }
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.assertNotIn("睡了", await self.greet("早安"))
        self.assertEqual(self.load()[OTHER], data[OTHER])
        self.assertEqual(self.load()[GROUP]["24"], data[GROUP]["24"])
        self.assertIn("9小时26分", await self.greet("早安", user=24))

    async def test_sleep_position_checks_year_month_and_day(self):
        for stamp, member in [
            ("2025-12-12T20:02:00", "22"),
            ("2026-11-12T20:02:00", "23"),
            ("2026-12-11T20:02:00", "24"),
            ("2026-12-12T20:02:00", "25"),
        ]:
            self.now = datetime.fromisoformat(stamp).replace(tzinfo=BEIJING)
            self.assertIn("第 1 个", await self.greet("晚安", user=member))
        self.assertIn("第 2 个", await self.greet("晚安", user="26", plugin=self.create()))
        self.now += timedelta(minutes=35)
        await self.greet("早安", user="26")
        self.assertIn("第 2 个", await self.greet("晚安", user="27"))

    async def test_beijing_date_is_independent_of_system_timezone(self):
        self.now = datetime(2028, 2, 28, 15, 59, tzinfo=timezone.utc)
        self.assertIn("2028-02-28 23:59:00", await self.greet("晚安"))
        self.now += timedelta(minutes=1)
        reply = await self.greet("晚安", user="24")
        self.assertIn("第 1 个", reply)
        self.assertIn("2028-02-29 00:00:00", reply)
        self.now += timedelta(hours=8)
        self.assertIn("8小时1分", await self.greet("早安"))

    async def test_session_scoped_clock_and_cooldown_restart(self):
        self.assertIn("第 1 个", await self.greet("晚安", 23))
        self.assertIn("第 1 个", await self.greet("晚安", session=OTHER))
        private = await self.greet("晚安", session=PRIVATE)
        self.assertNotIn("本群", private)
        self.assertIn("晚安", private)
        self.assertEqual(set(self.load()), {GROUP, OTHER, PRIVATE})
        before = self.path.read_bytes()
        self.now += timedelta(minutes=29, seconds=59)
        self.assertIn("1 分钟后", await self.greet("早安", plugin=self.create()))
        self.assertEqual(before, self.path.read_bytes())
        self.now += timedelta(seconds=1)
        self.assertIn("0小时30分", await self.greet("早安", user="23"))
        self.assertIn("0小时30分", await self.greet("早安", session=PRIVATE))
        self.assertTrue(self.load()[OTHER]["23"]["daily"]["night_time"])

    async def test_second_night_restarts_duration(self):
        await self.greet("晚安")
        self.now += timedelta(hours=2)
        await self.greet("晚安")
        self.now += timedelta(hours=6)
        self.assertIn("6小时0分", await self.greet("早安"))

    async def test_concurrent_wakes_across_instances_consume_only_one_night(self):
        await self.greet("晚安")
        self.now += timedelta(hours=8)
        another = self.create()
        replies = await asyncio.gather(
            *(self.greet("早安", plugin=another if i % 2 else self.plugin) for i in range(16))
        )
        self.assertEqual(sum("8小时0分" in x for x in replies), 1)
        self.assertEqual(sum("30 分钟后" in x for x in replies), 15)
        self.assertFalse(self.load()[GROUP]["23"]["daily"]["night_time"])

    async def test_concurrent_users_keep_all_records(self):
        replies = await asyncio.gather(*(self.greet("晚安", user=str(i)) for i in range(1, 33)))
        self.assertEqual(set(self.load()[GROUP]), {str(i) for i in range(1, 33)})
        for i in range(1, 33):
            self.assertEqual(sum(f"第 {i} 个" in x for x in replies), 1)
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])

    async def test_atomic_replace_write_and_sync_failures_do_not_consume_night(self):
        await self.greet("晚安")
        before = self.path.read_bytes()
        self.now += timedelta(hours=8)
        for target in ("os.replace", "os.fsync", "json.dump"):
            with (
                self.subTest(when=target),
                patch(target, side_effect=OSError("disk full")),
                patch.object(main.logger, "exception"),
            ):
                text = await self.greet("早安")
                self.assertIn("未能保存", text)
                self.assertNotIn("睡了", text)
            self.assertEqual(self.path.read_bytes(), before)
            self.assertEqual(list(self.path.parent.glob("*.tmp")), [])
        self.assertIn("8小时0分", await self.greet("早安", plugin=self.create()))

    async def test_first_write_failure_can_be_retried_immediately(self):
        with (
            patch("os.replace", side_effect=PermissionError()),
            patch.object(main.logger, "exception"),
        ):
            self.assertIn("未能保存", await self.greet("晚安"))
        self.assertFalse(self.path.exists())
        self.assertIn("第 1 个", await self.greet("晚安"))

    async def test_replace_uses_complete_sibling_temp_file(self):
        await self.greet("晚安")
        original = self.path.read_bytes()
        real_replace = os.replace

        def verify(temp, dst):
            self.assertEqual(Path(temp).parent, self.path.parent)
            self.assertEqual(Path(dst).read_bytes(), original)
            daily = json.loads(Path(temp).read_text(encoding="utf-8"))[GROUP]["23"]["daily"]
            self.assertTrue(daily["morning_time"])
            self.assertFalse(daily["night_time"])
            real_replace(temp, dst)

        self.now += timedelta(hours=1)
        with patch("os.replace", side_effect=verify) as replace:
            await self.greet("早安")
        replace.assert_called_once()

    async def test_invalid_storage_is_preserved(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for data in (
            b"{",
            b"[]",
            b"null",
            b"\xff",
            b'{"s":true}',
            b'{"s":{"user":{}}}',
            b'{"s":{"user":{"daily":{"night_time":"2060-99-99","morning_time":""}}}}',
        ):
            self.path.write_bytes(data)
            with self.subTest(data=data), patch.object(main.logger, "exception"):
                self.assertIn("未写入", await self.greet("早安"))
            self.assertEqual(self.path.read_bytes(), data)
        self.path.write_text("{}", encoding="utf-8")
        self.assertIn("晚安", await self.greet("晚安"))

    async def test_clock_rollback_cannot_report_negative_duration(self):
        await self.greet("晚安")
        before = self.path.read_bytes()
        self.now -= timedelta(hours=1)
        with patch.object(main.logger, "exception"):
            self.assertIn("系统时间", await self.greet("早安"))
        self.assertEqual(before, self.path.read_bytes())

    async def test_missing_sender_not_written(self):
        text = await self.greet("晚安", user="")
        self.assertIn("未记录", text)
        self.assertFalse(self.path.exists())

    async def test_opening_word_decides_greeting(self):
        text = await self.greet("早安，昨晚忘了说晚安")
        self.assertIn("早安", text)
        self.assertNotIn("第 1 个", text)
