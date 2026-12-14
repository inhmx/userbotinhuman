# Inhuman · 部署在自己服务器上的 Telegram 个人助手

<p align="center"><a href="../README.md">Русский</a> · <a href="en.md">English</a> · <a href="es.md">Español</a> · <a href="pt-br.md">Português (Brasil)</a> · <a href="de.md">Deutsch</a> · <a href="uk.md">Українська</a> · <a href="tr.md">Türkçe</a> · <a href="id.md">Bahasa Indonesia</a> · <a href="zh.md">简体中文</a> · <a href="ar.md">العربية</a></p>

用 `.brief` 回复消息，即可在本地提取摘要。发送 `.todo 确认预算` 添加任务。这两项功能都不需要 AI 密钥。

## 安装

在 Ubuntu 24.04 上打开终端，确保系统具备 systemd、Python 3、sudo、curl 和 tar。准备好 Telegram 数字用户 ID、API ID、API Hash 和独立机器人的令牌。启用 /setinline，并在机器人对话中点击「开始」。

[Telegram API](https://my.telegram.org) · [BotFather](https://t.me/BotFather) · [install.sh](../install.sh) · [MIT](../LICENSE)

选择 **9** 或 **zh**。安装程序会记住语言。Telegram 内的菜单为俄语。此命令会下载 main 分支并以 root 权限运行安装程序，请先检查源码。

~~~bash
( set -eo pipefail; d=$(mktemp -d); trap 'rm -rf -- "$d"' EXIT; curl -fsSL https://codeload.github.com/inhmx/userbotinhuman/tar.gz/refs/heads/main | tar -xz -C "$d" --strip-components=1; sudo bash "$d/install.sh" )
~~~

## 快速上手

- `.menu` — 在当前对话打开面板
- `.ping` — 查看 Telegram 延迟
- `.today` — 今日任务
- `.providers` — 连接 AI 服务商
- `.health` — 查看模型和测试结果

## 模块

将以下命令发送到「收藏夹」。检查步骤后点击「Установить」，再用 `.x_tidy` 回复列表即可去除重复行。

~~~text
.modlink https://github.com/inhmx/userbotinhuman/blob/main/examples/tidy.py
~~~

[tidy.py](../examples/tidy.py) · [JSON](../examples/topics.json) · [Module API · EN](modules.md#english)

## 隐私和维护

群成员可以看到你的提问和回答。AI 测试可能产生费用。消息删除通知默认开启，可通过 `.notify` 关闭。请勿公开密钥或会话文件。

再次运行安装命令即可更新。下方第一条命令用于诊断，第二条命令回滚至上一版代码。

~~~bash
sudo bash /root/inhuman-8.4.sh doctor
~~~

~~~bash
sudo bash /root/inhuman-8.4.sh rollback
~~~
