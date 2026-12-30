# AstrBot Essential

为 [AstrBot](https://github.com/Soulter/AstrBot) 提供娱乐指令。

## 安装

从 [v1.2.0 开发预览版](https://github.com/ma114514/astrbot_plugin_essential/releases/tag/v1.2.0) 下载 ZIP，在 AstrBot WebUI 上传安装。也可通过仓库地址安装。

```text
plugin i https://github.com/ma114514/astrbot_plugin_essential
```

## Web UI 配置

在 AstrBot Web UI 的「插件 → 已安装」中打开 `astrbot_plugin_essential` 的配置，编辑后保存。

- **今天吃什么的菜单**：所有群聊和私聊共享一份菜单。每行一道菜，可批量粘贴或清空。聊天中的增删会同步到这里。
- **喜报/悲报字体大小**：设置图片中的文字大小，默认为 65。
- **QQ 黑名单**：每行一个 QQ 号。该 QQ 号通过 OneBot 发来的群聊和私聊消息均无法触发本插件。

## 指令

- `moe` 获取随机动漫图片。一个来源超时、返回错误状态或内容为空时会尝试下一来源。
- `喜报 内容`、`悲报 内容` 生成对应的图片。
- `今天吃什么` 随机选择一道菜。
- `今天吃什么 添加 菜名1 菜名2` 添加菜品。
- `今天吃什么 删除 菜名1 菜名2` 删除菜品，并分别列出已删除和未找到的菜名。
- `喜加一` 查看 Epic 免费游戏。
- `早安`、`晚安` 记录睡眠时间。

在聊天指令中，含空格的菜名用英文双引号括起来，例如 `今天吃什么 删除 "鸡肉 沙拉"`。

## 早晚安记录

按北京时间记录。同一用户在同一会话内，两次问候至少间隔 30 分钟。切换群聊或私聊互不影响，重载后仍保留记录和间隔。

- 晚安会更新入睡时间。群里的顺序按本群当天已说晚安、尚未说早安的人数计算。
- 早安只结算最近一次未用过的晚安。没有对应晚安时省略时长。
- 记录保存在 AstrBot 数据目录的 `astrbot_plugin_essential_data.json`。写入时先保存到同目录临时文件，再原子替换。若提示记录异常，请先备份原文件，检查 JSON、系统时间和文件权限。

## 开发验证

使用 Python 3.12 和已安装依赖的 AstrBot 4.30.4 源码环境，设置 `ASTRBOT_SRC` 指向宿主源码根目录。仓库目录名应为 `astrbot_plugin_essential`。在该目录运行以下命令。使用 Ruff 0.15.22。

```bash
export PYTHONPATH="$ASTRBOT_SRC"
export ASTRBOT_ROOT="$(mktemp -d)"
mkdir -p "$ASTRBOT_ROOT/data/config" "$ASTRBOT_ROOT/data/plugins"
python -m pip check
ruff check .
ruff format --check .
python -m unittest discover -s tests -v
python -m compileall -q .
git diff --check
python scripts/package.py
archive=astrbot_plugin_essential_v1.2.0.zip
python -m zipfile -t "../$archive"
(cd .. && sha256sum -c "$archive.sha256")
python tests/integration_astrbot.py "../$archive"
```

集成测试用 AstrBot 插件管理器安装 ZIP，模拟 OneBot 消息并检查重载和停用。Epic 和随机图片接口使用模拟数据，测试不会给真实用户发消息。
