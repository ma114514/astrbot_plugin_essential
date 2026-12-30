"""早晚安记录。文件按会话、用户保存北京时间，读取和原子替换在同一把锁内。"""

import json
import os
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

BEIJING = timezone(timedelta(hours=8))
COOLDOWN = timedelta(minutes=30)
FILE_NAME = "astrbot_plugin_essential_data.json"
_lock = threading.Lock()


def now_beijing() -> datetime:
    return datetime.now(BEIJING)


@dataclass(frozen=True)
class Greeting:
    time: str
    sleep_minutes: int | None = None
    position: int | None = None
    retry_minutes: int | None = None


def _timestamp(value: str) -> datetime | None:
    if value == "":
        return None
    if not isinstance(value, str):
        raise ValueError("早晚安时间必须为字符串")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is not None or parsed.isoformat(" ", timespec="seconds") != value:
        raise ValueError("早晚安时间格式错误")
    return parsed.replace(tzinfo=BEIJING)


def _read(path: Path) -> dict:
    try:
        with path.open(encoding="utf-8") as file:
            records = json.load(file)
    except FileNotFoundError:
        return {}
    if not isinstance(records, dict):
        raise ValueError("早晚安记录格式错误")
    for session, people in records.items():
        if not session or not isinstance(people, dict):
            raise ValueError("早晚安会话格式错误")
        for member, record in people.items():
            daily = record.get("daily") if isinstance(record, dict) else None
            if not member or not isinstance(daily, dict):
                raise ValueError("早晚安成员记录格式错误")
            _timestamp(daily.get("night_time"))
            _timestamp(daily.get("morning_time"))
    return records


def _replace(path: Path, records: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            encoding="utf-8",
            delete=False,
        ) as file:
            temp = Path(file.name)
            json.dump(records, file, ensure_ascii=False, separators=(",", ":"))
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def record_greeting(path: Path, session: str, member: str, night: bool) -> Greeting:
    """在线程中完成一次读、判断和写入。只在成功替换文件后返回本次结果。"""
    with _lock:
        if not session or not member:
            raise ValueError("缺少会话或用户标识")
        records = _read(path)
        people = records.setdefault(session, {})
        now = now_beijing().astimezone(BEIJING).replace(microsecond=0)
        current = now.replace(tzinfo=None).isoformat(" ", timespec="seconds")
        previous = people.get(member)
        last_night = None
        if previous:
            daily = previous["daily"]
            morning = _timestamp(daily["morning_time"])
            last_night = _timestamp(daily["night_time"])
            last = morning or last_night
            if last is not None:
                if last > now:
                    raise ValueError("记录时间晚于当前时间")
                left = COOLDOWN - (now - last)
                if left > timedelta():
                    return Greeting(current, retry_minutes=(left.seconds + 59) // 60)
            if morning:
                last_night = None

        people[member] = {
            "daily": {
                "night_time": current if night else "",
                "morning_time": "" if night else current,
            }
        }
        position = minutes = None
        if night:
            today = now.date().isoformat()
            position = sum(
                1
                for record in people.values()
                if not record["daily"]["morning_time"]
                and record["daily"]["night_time"][:10] == today
            )
        elif last_night:
            minutes = (now - last_night) // timedelta(minutes=1)
        _replace(path, records)
        return Greeting(current, sleep_minutes=minutes, position=position)
