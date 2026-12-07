# AstrBot Essential

为 [AstrBot](https://github.com/Soulter/AstrBot) 提供娱乐指令。

## 安装

```text
plugin i https://github.com/ma114514/astrbot_plugin_essential
```

## Web UI 配置

在 AstrBot Web UI 的「插件 → 已安装」中打开 `astrbot_plugin_essential` 的配置，编辑后保存。

- **今天吃什么的菜单**：每行一道菜，可以批量粘贴或清空。聊天里的添加和删除也会保存到这里。
- **QQ 黑名单**：每行一个 QQ 号。该 QQ 号通过 OneBot 发来的群聊和私聊消息均无法触发本插件。

## 指令

- `moe` 获取随机动漫图片。
- `喜报 内容`、`悲报 内容` 生成对应的图片。
- `今天吃什么` 随机选择一道菜。
- `今天吃什么 添加 菜名1 菜名2` 添加菜品。
- `今天吃什么 删除 菜名1 菜名2` 删除菜品，并分别列出已删除和未找到的菜名。
- `喜加一` 查看 Epic 免费游戏。
- `早安`、`晚安` 记录睡眠时间。

在聊天指令中，含空格的菜名用英文双引号括起来，例如 `今天吃什么 删除 "鸡肉 沙拉"`。
