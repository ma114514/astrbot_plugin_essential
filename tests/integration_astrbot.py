"""在独立 AstrBot 数据目录中安装 ZIP，使用内存中的 OneBot 对端。"""

import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

NAME = "astrbot_plugin_essential"


async def exercise(root, archive):
    from aiocqhttp import Event
    from astrbot import __version__
    from astrbot.core import astrbot_config as config
    from astrbot.core import db_helper, sp
    from astrbot.core.astrbot_config_mgr import AstrBotConfigManager
    from astrbot.core.pipeline.context import PipelineContext
    from astrbot.core.pipeline.process_stage.method.star_request import (
        StarRequestSubStage,
    )
    from astrbot.core.pipeline.waking_check.stage import WakingCheckStage
    from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_platform_adapter import (
        AiocqhttpAdapter,
    )
    from astrbot.core.star.context import Context
    from astrbot.core.star.star_manager import PluginManager
    from astrbot.core.umop_config_router import UmopConfigRouter
    from astrbot.core.utils.metrics import Metric

    print("AstrBot", __version__)
    config["wake_prefix"] = ["/"]
    config["admins_id"] = ["99"]
    router = UmopConfigRouter(sp)
    await router.initialize()
    profiles = AstrBotConfigManager(config, router, sp)
    await profiles.initialize()
    adapter = AiocqhttpAdapter(
        {"id": "test-qq", "ws_reverse_host": "localhost", "ws_reverse_port": 0},
        {},
        asyncio.Queue(),
    )
    platforms = SimpleNamespace(platform_insts=[adapter], get_insts=lambda: [adapter])
    context = Context(
        asyncio.Queue(),
        config,
        db_helper,
        Mock(),
        platforms,
        Mock(),
        Mock(),
        SimpleNamespace(default_persona=""),
        profiles,
        Mock(),
        Mock(),
    )
    manager = PluginManager(context, config)
    manager.reserved_plugin_path = str(root / "no-builtins")
    copy = root / archive.name
    shutil.copyfile(archive, copy)
    pipeline = PipelineContext(config, manager, "default")
    waking, handlers = WakingCheckStage(), StarRequestSubStage()
    await waking.initialize(pipeline)
    await handlers.initialize(pipeline)
    ids = iter(range(1, 100))

    async def dispatch(text, group=1234, sender=99):
        raw = Event(
            {
                "time": 1800000000,
                "self_id": 101,
                "post_type": "message",
                "message_type": "group" if group else "private",
                "sub_type": "normal",
                "message_id": next(ids),
                "group_id": group,
                "user_id": sender,
                "sender": {"user_id": sender, "nickname": "测试成员"},
                "message": [{"type": "text", "data": {"text": text}}],
                "raw_message": text,
            }
        )
        event = adapter.create_event(await adapter.convert_message(raw))
        await waking.process(event)
        replies = []
        if not event.is_stopped():
            async for _ in handlers.process(event):
                if result := event.get_result():
                    replies.extend(getattr(part, "text", "") for part in result.chain)
        return "\n".join(replies)

    with patch.object(Metric, "upload", new=AsyncMock()):
        await manager.install_plugin_from_file(str(copy))
        metadata = context.get_registered_star(NAME)
        assert metadata.initialized
        assert Path(metadata.module.__file__).is_relative_to(root / "data/plugins")
        from datetime import datetime, timedelta, timezone

        clock = datetime(2026, 12, 31, 15, 20, tzinfo=timezone.utc)

        def freeze():
            meta = context.get_registered_star(NAME)
            module = sys.modules[meta.module.__package__ + ".sleep_log"]
            module.now_beijing = lambda: clock
            return meta.star_cls

        async def reload_plugin():
            assert await manager.reload(NAME) == (True, None)
            return freeze()

        plugin = freeze()
        path = root / "data/astrbot_plugin_essential_data.json"
        assert plugin.sleep_path == path
        metadata.config.update(blocked_qq_ids="20", food_menu="土豆")
        await metadata.config.save_config_async()
        plugin = await reload_plugin()
        assert not await dispatch("/晚安", sender=20)
        assert not await dispatch("早安", group=0, sender=20)
        assert not path.exists()
        reply = await dispatch("/晚安")
        assert "第 1 个" in reply and "2026-12-31 23:20" in reply, reply
        assert "第 2 个" in await dispatch("/晚安", sender=42)
        private = await dispatch("早安", group=0)
        assert "早安" in private and "睡了" not in private and "本群" not in private, private
        assert "第 1 个" in await dispatch("/晚安", group=976)
        data = json.loads(path.read_text())
        assert set(data) == {
            "test-qq:GroupMessage:1234",
            "test-qq:GroupMessage:976",
            "test-qq:FriendMessage:99",
        }, data.keys()
        before = path.read_bytes()
        plugin = await reload_plugin()
        assert "30 分钟" in await dispatch("/早安")
        assert path.read_bytes() == before
        clock += timedelta(hours=8, minutes=17)
        reply = await dispatch("/早安")
        assert "8小时17分" in reply and "2027-01-01 07:37" in reply, reply
        print("Midnight and year boundary, restart, scoped cooldown, first wake:", reply)
        plugin = await reload_plugin()
        clock += timedelta(minutes=30)
        reply = await dispatch("/早安")
        assert "睡了" not in reply and "早安" in reply, reply
        assert "第 1 个" in await dispatch("/晚安", sender=51)
        assert "8小时47分" in await dispatch("/早安", group=976)
        assert "睡了" not in await dispatch("/早安", sender=52)
        assert "未找到" in await dispatch('/今天吃什么 删除 "不存在 的菜"')
        assert "已添加" in await dispatch('/今天吃什么 添加 "萝卜 汤"')
        assert "已删除" in await dispatch("/今天吃什么 删除 土豆")
        plugin = await reload_plugin()
        assert "萝卜 汤" in await dispatch("/今天吃什么")
        assert not await dispatch("/今天吃什么", sender=20)
        print(
            "No double settlement, new sleep count, group/private isolation, blacklist, shared menu and reload passed"
        )
        await manager.turn_off_plugin(NAME)
        assert path.read_bytes() and not list(path.parent.glob(".*.tmp"))


async def run(root, archive):
    from astrbot.core import db_helper, sp

    try:
        await db_helper.initialize()
        await sp.initialize()
        await exercise(root, archive)
    finally:
        await sp.close()
        await db_helper.engine.dispose()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        for item in ("config", "plugins"):
            (Path(directory) / "data" / item).mkdir(parents=True)
        os.environ["ASTRBOT_ROOT"] = directory
        sys.path.insert(0, directory)
        asyncio.run(run(Path(directory), Path(sys.argv[1]).resolve()))
    print(NAME, "ZIP install, commands, simulated OneBot, reload and shutdown passed")
