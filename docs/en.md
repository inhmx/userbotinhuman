# Inhuman userbot

<p align="center"><a href="../README.md">Русский</a> · <a href="en.md">English</a> · <a href="es.md">Español</a> · <a href="pt-br.md">Português (Brasil)</a> · <a href="de.md">Deutsch</a> · <a href="uk.md">Українська</a> · <a href="tr.md">Türkçe</a> · <a href="id.md">Bahasa Indonesia</a> · <a href="zh.md">简体中文</a> · <a href="ar.md">العربية</a></p>

[MIT](../LICENSE) · [Module recipes](modules.md#english) · [Contributing](../CONTRIBUTING.md)

A self-hosted Telegram assistant for your own account. Run commands in the conversation you are reading. The companion bot supplies interactive rich messages and optional Telegram Business actions. Only the owner can operate the controls. **People in the chat can still read your commands and public answers.**

## Try it without an AI account

Open Saved Messages and type `.ping` to measure the Telegram round trip. Send a list with repeated lines, install [tidy.py](../examples/tidy.py) and reply to the list with `.x_tidy`. Use `.today` to see your tasks. These features run locally.

## Install on Ubuntu 24.04

Use a terminal on a dedicated Linux host with systemd, Python 3, sudo, curl and tar. Have your numeric Telegram user ID, [API ID and hash](https://my.telegram.org) and a separate [BotFather](https://t.me/BotFather) bot token ready. Enable /setinline for that bot and press Start in its private chat. Review [install.sh](../install.sh), [build.py](../build.py) and [footer](../footer) before running downloaded code as root.

```bash
( set -eo pipefail; d=$(mktemp -d); trap 'rm -rf -- "$d"' EXIT; curl -fsSL https://codeload.github.com/inhmx/userbotinhuman/tar.gz/refs/heads/main | tar -xz -C "$d" --strip-components=1; sudo bash "$d/install.sh" )
```

Choose **2** or **en** at the language prompt. Updates reuse your selection. This selects English setup prompts. Telegram menus and some diagnostics are in Russian. Enter credentials only on your own server. Repeat the command to update. With a local checkout, use `sudo bash install.sh en` to switch the installer language.

| Command | Result |
|---|---|
| `.menu` | Open the panel in the current chat |
| `.providers` | Connect an OpenAI-compatible provider via Добавить |
| `.ask explain this` | Ask about a message you replied to |
| `.health` | Inspect catalog updates and model checks |
| `.notify` | Disable deletion alerts or manage exclusions |
| `.modules` | Build and import recipes |

Catalogs refresh every ten minutes. Generation probes require opt-in and may cost money. Deletion alerts are enabled by default and use a temporary memory buffer of up to 6,000 items for up to 12 hours. Telegram may omit deletion events. Disable alerts if inappropriate for your chats. Business moderation can permanently delete messages.

Run `sudo bash /root/inhuman-8.4.sh doctor` for diagnostics or `sudo bash /root/inhuman-8.4.sh rollback` to switch back to the previous code. Back up your private data separately. Never publish the personalized script, session, API keys, database or backup archives.
