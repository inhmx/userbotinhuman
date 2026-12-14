#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "$(realpath "$0")")"
if (( EUID != 0 )); then echo 'Запусти через sudo / Run with sudo.' >&2; exit 1; fi
if [[ ! -t 0 ]]; then echo 'Нужен терминал / Interactive terminal required.' >&2; exit 1; fi
mode=manual
options=(--interactive)
lang=${1:-}
if [[ -f /opt/dmgtg/managed && -L /opt/dmgtg/current ]]; then
    mode=update
    owner=$(sed -nE 's/^OWNER = ([0-9]+)$/\1/p' /opt/dmgtg/current/assistant.py)
    if [[ -z $lang ]]; then
        lang=$(sed -nE 's/^INSTALL_LANGUAGE = "([a-z-]+)"$/\1/p' /opt/dmgtg/current/assistant.py)
        lang=${lang:-ru}
    fi
    options+=(--owner-id "$owner")
fi
python3 -I -X utf8 build.py "${options[@]}" --language "$lang"
bash -n inhuman-8.4.sh
install -m 700 inhuman-8.4.sh /root/inhuman-8.4.sh
exec bash /root/inhuman-8.4.sh "$mode"
