#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "$(realpath "$0")")"
if (( EUID != 0 )); then echo 'Запусти через sudo / Run with sudo.' >&2; exit 1; fi
if [[ ! -t 0 ]]; then echo 'Нужен терминал / Interactive terminal required.' >&2; exit 1; fi
mode=manual
owner=''
lang=${1:-}
if [[ -f /opt/dmgtg/managed && -L /opt/dmgtg/current ]]; then
    mode=update
    owner=$(sed -nE 's/^OWNER = ([0-9]+)$/\1/p' /opt/dmgtg/current/assistant.py)
    if [[ -z $lang ]]; then
        lang=$(sed -nE 's/^INSTALL_LANGUAGE = "(ru|en)"$/\1/p' /opt/dmgtg/current/assistant.py)
        lang=${lang:-ru}
    fi
fi
if [[ -z $lang ]]; then
    read -rp 'Язык установки / Setup language [1 Русский, 2 English] (1): ' lang
fi
case "$lang" in
    1|ru|'') lang=ru ;;
    2|en) lang=en ;;
    *) echo 'Выбери 1 или 2 / Choose 1 or 2.' >&2; exit 1 ;;
esac
say(){ if [[ $lang == en ]]; then echo "$2"; else echo "$1"; fi; }
if [[ $mode == manual ]]; then
    say 'Понадобятся Telegram ID, API ID, API Hash и токен бота.' 'Have your Telegram ID, API ID, API Hash and bot token ready. Telegram menus are in Russian.'
    read -rp "$(say 'Числовой Telegram ID владельца' 'Numeric owner Telegram ID'): " owner
fi
if [[ ! $owner =~ ^[1-9][0-9]{0,15}$ ]]; then
    say 'Проверь ID владельца.' 'Check the owner ID.' >&2
    exit 1
fi
python3 -I build.py --owner-id "$owner" --language "$lang"
bash -n inhuman-8.4.sh
install -m 700 inhuman-8.4.sh /root/inhuman-8.4.sh
exec bash /root/inhuman-8.4.sh "$mode"
