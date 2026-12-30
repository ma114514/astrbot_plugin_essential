import asyncio
import datetime
import logging
import os
import random
import shlex
from pathlib import Path

import aiohttp
from PIL import Image as PILImage
from PIL import ImageDraw as PILImageDraw
from PIL import ImageFont as PILImageFont
from astrbot.api import AstrBotConfig
from astrbot.api.event import AstrMessageEvent, CommandResult, filter
from astrbot.api.message_components import Image
from astrbot.api.star import Context, Star
from astrbot.core.utils.astrbot_path import get_astrbot_data_path

from .sleep_log import FILE_NAME, record_greeting

logger = logging.getLogger("astrbot")


class AllowedSender(filter.CustomFilter):
    blocked_qq_ids: frozenset[str] = frozenset()

    def filter(self, event: AstrMessageEvent, config: AstrBotConfig) -> bool:
        return (
            event.get_platform_name() != "aiocqhttp"
            or event.get_sender_id() not in self.blocked_qq_ids
        )


class Main(Star):
    def __init__(self, context: Context, config: AstrBotConfig) -> None:
        super().__init__(context)
        self.config = config
        AllowedSender.blocked_qq_ids = frozenset(
            qq_id.strip() for qq_id in config["blocked_qq_ids"].splitlines() if qq_id.strip()
        )
        self.sleep_path = Path(get_astrbot_data_path()) / FILE_NAME

        # moe
        self.moe_urls = [
            "https://t.mwm.moe/pc/",
            "https://t.mwm.moe/mp",
            "https://www.loliapi.com/acg/",
            "https://www.loliapi.com/acg/pc/",
        ]

    def _get_report_font_size(self) -> int:
        size = self.config.get("report_font_size", 65)
        try:
            size = int(size)
        except (TypeError, ValueError):
            return 65
        return size if size > 0 else 65

    @filter.command("喜报")
    @filter.custom_filter(AllowedSender, False)
    async def congrats(self, message: AstrMessageEvent):
        """喜报生成器"""
        msg = message.message_str.replace("喜报", "").strip()
        for i in range(20, len(msg), 20):
            msg = msg[:i] + "\n" + msg[i:]

        path = os.path.abspath(os.path.dirname(__file__))
        bg = path + "/congrats.jpg"
        img = PILImage.open(bg)
        draw = PILImageDraw.Draw(img)
        font = PILImageFont.truetype(path + "/simhei.ttf", self._get_report_font_size())

        # Calculate the width and height of the text
        text_width, text_height = draw.textbbox((0, 0), msg, font=font)[2:4]

        # Calculate the starting position of the text to center it.
        x = (img.size[0] - text_width) / 2
        y = (img.size[1] - text_height) / 2

        draw.text(
            (x, y),
            msg,
            font=font,
            fill=(255, 0, 0),
            stroke_width=3,
            stroke_fill=(255, 255, 0),
        )

        img.save("congrats_result.jpg")
        return CommandResult().file_image("congrats_result.jpg")

    @filter.command("悲报")
    @filter.custom_filter(AllowedSender, False)
    async def uncongrats(self, message: AstrMessageEvent):
        """悲报生成器"""
        msg = message.message_str.replace("悲报", "").strip()
        for i in range(20, len(msg), 20):
            msg = msg[:i] + "\n" + msg[i:]

        path = os.path.abspath(os.path.dirname(__file__))
        bg = path + "/uncongrats.jpg"
        img = PILImage.open(bg)
        draw = PILImageDraw.Draw(img)
        font = PILImageFont.truetype(path + "/simhei.ttf", self._get_report_font_size())

        # Calculate the width and height of the text
        text_width, text_height = draw.textbbox((0, 0), msg, font=font)[2:4]

        # Calculate the starting position of the text to center it.
        x = (img.size[0] - text_width) / 2
        y = (img.size[1] - text_height) / 2

        draw.text(
            (x, y),
            msg,
            font=font,
            fill=(0, 0, 0),
            stroke_width=3,
            stroke_fill=(255, 255, 255),
        )

        img.save("uncongrats_result.jpg")
        return CommandResult().file_image("uncongrats_result.jpg")

    @filter.command("moe")
    @filter.custom_filter(AllowedSender, False)
    async def get_moe(self, message: AstrMessageEvent):
        """随机动漫图片"""
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
            for url in random.sample(self.moe_urls, len(self.moe_urls)):
                try:
                    async with session.get(url) as resp:
                        if resp.status != 200:
                            continue
                        data = await resp.read()
                        if data:
                            break
                except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                    logger.warning("图片来源请求失败（%s），尝试下一来源", type(exc).__name__)
            else:
                return CommandResult().message("获取图片失败，请稍后重试。")
        return CommandResult(chain=[Image.fromBytes(data)])

    def _save_food_menu(self, foods: list[str]) -> bool:
        previous_menu = self.config["food_menu"]
        self.config["food_menu"] = "\n".join(foods)
        try:
            self.config.save_config()
        except OSError:
            self.config["food_menu"] = previous_menu
            logger.exception("保存今天吃什么的菜单失败")
            return False
        return True

    @filter.command("今天吃什么")
    @filter.custom_filter(AllowedSender, False)
    async def what_to_eat(self, message: AstrMessageEvent):
        """随机选一道菜，或添加、删除菜单里的菜名。"""
        foods = [name.strip() for name in self.config["food_menu"].splitlines() if name.strip()]
        parts = message.message_str.split(maxsplit=2)
        action = parts[1] if len(parts) > 1 else ""
        if action not in ("添加", "删除"):
            if not foods:
                return CommandResult().message(
                    "菜单为空。发送“今天吃什么 添加 菜名”，或在 Web UI 添加。"
                )
            return CommandResult().message(f"今天吃 {random.choice(foods)}！")

        usage = f"格式：今天吃什么 {action} 菜名1 菜名2（含空格的菜名用英文双引号括起来）"
        try:
            names = shlex.split(parts[2]) if len(parts) == 3 else []
        except ValueError:
            return CommandResult().message(usage)
        names = [name.strip() for name in names if name.strip()]
        if not names or any(len(name.splitlines()) != 1 for name in names):
            return CommandResult().message(usage)

        if action == "添加":
            if not self._save_food_menu(foods + names):
                return CommandResult().message("菜单保存失败，请重试。")
            return CommandResult().message("已添加：" + "、".join(names))

        requested = dict.fromkeys(names)
        removed = [name for name in requested if name in foods]
        missing = [name for name in requested if name not in foods]
        if removed:
            remaining = [name for name in foods if name not in requested]
            if not self._save_food_menu(remaining):
                return CommandResult().message("菜单保存失败，请重试。")

        result = []
        if removed:
            result.append("已删除：" + "、".join(removed))
        if missing:
            result.append("未找到：" + "、".join(missing))
        return CommandResult().message("\n".join(result))

    @filter.command("喜加一")
    @filter.custom_filter(AllowedSender, False)
    async def epic_free_game(self, message: AstrMessageEvent):
        """EPIC 喜加一"""
        url = "https://store-site-backend-static-ipv4.ak.epicgames.com/freeGamesPromotions"

        async with aiohttp.ClientSession() as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return CommandResult().error("请求失败")
                data = await resp.json()

        games = []
        upcoming = []

        for game in data["data"]["Catalog"]["searchStore"]["elements"]:
            title = game.get("title", "未知")
            try:
                if not game.get("promotions"):
                    continue
                original_price = game["price"]["totalPrice"]["fmtPrice"]["originalPrice"]
                discount_price = game["price"]["totalPrice"]["fmtPrice"]["discountPrice"]
                promotions = game["promotions"]["promotionalOffers"]
                upcoming_promotions = game["promotions"]["upcomingPromotionalOffers"]

                if promotions:
                    promotion = promotions[0]["promotionalOffers"][0]
                else:
                    promotion = upcoming_promotions[0]["promotionalOffers"][0]
                start = promotion["startDate"]
                end = promotion["endDate"]
                # 2024-09-19T15:00:00.000Z
                start_utc8 = datetime.datetime.strptime(
                    start, "%Y-%m-%dT%H:%M:%S.%fZ"
                ) + datetime.timedelta(hours=8)
                start_human = start_utc8.strftime("%Y-%m-%d %H:%M")
                end_utc8 = datetime.datetime.strptime(
                    end, "%Y-%m-%dT%H:%M:%S.%fZ"
                ) + datetime.timedelta(hours=8)
                end_human = end_utc8.strftime("%Y-%m-%d %H:%M")
                discount = float(promotion["discountSetting"]["discountPercentage"])
                if discount != 0:
                    # 过滤掉不是免费的游戏
                    continue

                if promotions:
                    games.append(
                        f"【{title}】\n原价: {original_price} | 现价: {discount_price}\n活动时间: {start_human} - {end_human}"
                    )
                else:
                    upcoming.append(
                        f"【{title}】\n原价: {original_price} | 现价: {discount_price}\n活动时间: {start_human} - {end_human}"
                    )

            except BaseException as e:
                raise e
                games.append(f"处理 {title} 时出现错误")

        if len(games) == 0:
            return CommandResult().message("暂无免费游戏")
        return (
            CommandResult()
            .message(
                "【EPIC 喜加一】\n"
                + "\n\n".join(games)
                + "\n\n"
                + "【即将免费】\n"
                + "\n\n".join(upcoming)
            )
            .use_t2i(False)
        )

    @filter.regex(r"^(早安|晚安)")
    @filter.custom_filter(AllowedSender, False)
    async def good_morning(self, message: AstrMessageEvent):
        """按会话记录晚安，并在下一次早安结算睡眠时长。"""
        # 灵感来自 https://github.com/MinatoAquaCrews/nonebot_plugin_morning
        sender = message.message_obj.sender
        user_id = str(sender.user_id or "")
        session = message.unified_msg_origin
        if not user_id or not session:
            return CommandResult().message("无法识别会话或用户，未记录本次问候。").use_t2i(False)
        night = message.message_str.strip().startswith("晚安")
        try:
            entry = await asyncio.to_thread(
                record_greeting, self.sleep_path, session, user_id, night
            )
        except ValueError:
            logger.exception("早晚安记录无法解析，已保留原文件")
            return (
                CommandResult()
                .message("早晚安记录格式或时间异常，未写入。请管理员检查数据文件和系统时间。")
                .use_t2i(False)
            )
        except OSError:
            logger.exception("读写早晚安记录失败")
            return (
                CommandResult()
                .message("未能保存早晚安记录，请检查存储空间和文件权限后重试。")
                .use_t2i(False)
            )

        if entry.retry_minutes is not None:
            return (
                CommandResult()
                .message(f"请在 {entry.retry_minutes} 分钟后再说早安或晚安。")
                .use_t2i(False)
            )
        name = f"，{sender.nickname}" if sender.nickname else ""
        text = f"{'晚安' if night else '早安'}{name}！\n{entry.time}"
        if entry.position is not None and message.get_group_id():
            text += f"，你是本群今天第 {entry.position} 个睡觉的。"
        elif entry.sleep_minutes is not None:
            hours, minutes = divmod(entry.sleep_minutes, 60)
            text += f"，你睡了 {hours}小时{minutes}分。"
        return CommandResult().message(text).use_t2i(False)
