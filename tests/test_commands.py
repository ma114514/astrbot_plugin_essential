"""其余命令的离线回归。图片仅使用随插件分发的测试素材。"""

import base64
import os
import sys
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from astrbot_plugin_essential import main

ROOT = Path(__file__).resolve().parents[1]


class Config(dict):
    def save_config(self):
        self.saved = self["food_menu"]


class Commands(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(chdir(temp.name))
        self.enterContext(patch.dict(os.environ, {"ASTRBOT_ROOT": temp.name}))
        self.config = Config(food_menu="", blocked_qq_ids="20\n 21\n")
        self.plugin = main.Main(Mock(), self.config)

    async def menu(self, command):
        result = await self.plugin.what_to_eat(SimpleNamespace(message_str="今天吃什么" + command))
        return result.chain[0].text

    async def test_menu_persists_quoted_names_and_reports_missing(self):
        self.assertIn("菜单为空", await self.menu(""))
        await self.menu(' 添加 米饭 "鸡肉 沙拉"')
        self.assertEqual(self.config.saved, "米饭\n鸡肉 沙拉")
        res = await self.menu(' 删除 "鸡肉 沙拉" 面包')
        self.assertIn("已删除：鸡肉 沙拉", res)
        self.assertIn("未找到：面包", res)
        self.assertEqual(self.config.saved, "米饭")
        self.assertEqual(await self.menu(""), "今天吃 米饭！")
        self.assertIn("格式", await self.menu(' 添加 "'))
        self.assertEqual(self.config.saved, "米饭")

    async def test_menu_failed_write_restores_old_value(self):
        self.config["food_menu"] = "米饭"
        with (
            patch.object(self.config, "save_config", side_effect=OSError()),
            patch.object(main.logger, "exception"),
        ):
            self.assertIn("失败", await self.menu(" 添加 萝卜"))
        self.assertEqual(self.config["food_menu"], "米饭")

    def test_sender_filter_is_limited_to_qq(self):
        for sender, platform, expected in [
            ("20", "aiocqhttp", False),
            ("21", "aiocqhttp", False),
            ("22", "aiocqhttp", True),
            ("20", "webchat", True),
        ]:
            event = SimpleNamespace(
                get_sender_id=Mock(return_value=sender),
                get_platform_name=Mock(return_value=platform),
            )
            self.assertEqual(main.AllowedSender().filter(event, self.config), expected)

    async def test_report_font_and_assets(self):
        for name, handler, text in (
            ("congrats", self.plugin.congrats, "喜报 测试"),
            ("uncongrats", self.plugin.uncongrats, "悲报 测试"),
        ):
            result = await handler(SimpleNamespace(message_str=text))
            self.assertTrue(result.chain)
            with (
                Image.open(ROOT / f"{name}.jpg") as background,
                Image.open(f"{name}_result.jpg") as image,
            ):
                self.assertEqual(image.size, background.size)
                image.verify()
        self.config["report_font_size"] = 0
        self.assertEqual(self.plugin._get_report_font_size(), 65)
        self.config["report_font_size"] = "32"
        self.assertEqual(self.plugin._get_report_font_size(), 32)

    def mock_http(self):
        session = MagicMock()
        session.__aenter__.return_value = session
        self.enterContext(patch.object(main.aiohttp, "ClientSession", return_value=session))
        response = session.get.return_value.__aenter__.return_value
        response.status = 200
        return response

    async def test_failed_media_requests_do_not_empty_a_previous_file(self):
        response = self.mock_http()
        path = Path("moe.jpg")
        path.write_bytes(b"existing")
        for status, values in ((503, []), (200, [b""] * 4), (200, [TimeoutError()] * 4)):
            with self.subTest(status=status), patch.object(main.logger, "warning"):
                response.status = status
                response.read = AsyncMock(side_effect=values)
                text = (await self.plugin.get_moe(None)).chain[0].text
                self.assertIn("失败", text)
                self.assertEqual(path.read_bytes(), b"existing")

    async def test_unavailable_image_source_can_fall_back(self):
        response = self.mock_http()
        image = (ROOT / "congrats.jpg").read_bytes()
        response.read = AsyncMock(side_effect=[TimeoutError(), image])
        with patch.object(main.logger, "warning"):
            result = await self.plugin.get_moe(None)
        self.assertEqual(base64.b64decode(result.chain[0].file.removeprefix("base64://")), image)
        self.assertFalse(Path("moe.jpg").exists())

    async def test_image_command_with_fixture(self):
        image = (ROOT / "congrats.jpg").read_bytes()
        response = self.mock_http()
        response.read = AsyncMock(return_value=image)
        result = await self.plugin.get_moe(None)
        self.assertTrue(result.chain)
        self.assertEqual(base64.b64decode(result.chain[0].file.removeprefix("base64://")), image)
        self.assertFalse(Path("moe.jpg").exists())

    async def test_epic_offers_and_local_time(self):
        response = self.mock_http()

        def game(title, future):
            offers = [
                {
                    "promotionalOffers": [
                        {
                            "startDate": "2026-03-01T21:00:00.000Z",
                            "endDate": "2026-03-10T15:59:00.000Z",
                            "discountSetting": {"discountPercentage": 0},
                        }
                    ]
                }
            ]
            return {
                "title": title,
                "price": {
                    "totalPrice": {"fmtPrice": {"originalPrice": "99", "discountPrice": "0"}}
                },
                "promotions": {
                    "promotionalOffers": [] if future else offers,
                    "upcomingPromotionalOffers": offers if future else [],
                },
            }

        response.json = AsyncMock(
            return_value={
                "data": {
                    "Catalog": {
                        "searchStore": {
                            "elements": [game("当前游戏", False), game("预告游戏", True)]
                        }
                    }
                }
            }
        )
        result = await self.plugin.epic_free_game(None)
        text = result.chain[0].text
        self.assertIn("当前游戏", text)
        self.assertIn("预告游戏", text)
        self.assertIn("2026-03-02 05:00", text)
