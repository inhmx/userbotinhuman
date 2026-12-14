# Inhuman · Dein Telegram-Assistent auf dem eigenen Server

<p align="center"><a href="../README.md">Русский</a> · <a href="en.md">English</a> · <a href="es.md">Español</a> · <a href="pt-br.md">Português (Brasil)</a> · <a href="de.md">Deutsch</a> · <a href="uk.md">Українська</a> · <a href="tr.md">Türkçe</a> · <a href="id.md">Bahasa Indonesia</a> · <a href="zh.md">简体中文</a> · <a href="ar.md">العربية</a></p>

Antworte mit `.brief` auf eine Nachricht, um sie lokal zusammenzufassen. Mit `.todo Angebot prüfen` legst du eine Aufgabe an. Für beides brauchst du keinen KI-Schlüssel.

## Installation

Öffne ein Terminal unter Ubuntu 24.04 mit systemd, Python 3, sudo, curl und tar. Halte deine numerische Telegram-ID, API ID, API Hash und das Token eines eigenen Bots bereit. Aktiviere /setinline und tippe im Bot-Chat auf Start.

[Telegram API](https://my.telegram.org) · [BotFather](https://t.me/BotFather) · [install.sh](../install.sh) · [MIT](../LICENSE)

Wähle **5** oder **de**. Die Auswahl wird gespeichert. Die Menüs in Telegram sind auf Russisch. Der Befehl lädt den Branch main und startet die Installation als root. Prüfe zuvor den Quellcode.

~~~bash
( set -eo pipefail; d=$(mktemp -d); trap 'rm -rf -- "$d"' EXIT; curl -fsSL https://codeload.github.com/inhmx/userbotinhuman/tar.gz/refs/heads/main | tar -xz -C "$d" --strip-components=1; sudo bash "$d/install.sh" )
~~~

## Erste Schritte

- `.menu` — Menü im aktuellen Chat
- `.ping` — Telegram-Latenz
- `.today` — Heutige Aufgaben
- `.providers` — KI-Anbieter verbinden
- `.health` — Modelle und Tests

## Module

Sende die folgende Zeile an deine gespeicherten Nachrichten. Prüfe die Schritte und tippe auf «Установить». Antworte mit `.x_tidy` auf eine Liste, um doppelte Zeilen zu entfernen.

~~~text
.modlink https://github.com/inhmx/userbotinhuman/blob/main/examples/tidy.py
~~~

[tidy.py](../examples/tidy.py) · [JSON](../examples/topics.json) · [Module API · EN](modules.md#english)

## Datenschutz und Wartung

In Gruppen sehen andere deine Fragen und Antworten. KI-Tests können Kosten verursachen. Benachrichtigungen zu gelöschten Nachrichten sind standardmäßig aktiv. Mit `.notify` schaltest du sie aus. Veröffentliche keine Schlüssel oder Sitzungsdateien.

Führe den Installationsbefehl zum Aktualisieren erneut aus. Die erste Zeile prüft den Status, die zweite stellt den vorherigen Code wieder her.

~~~bash
sudo bash /root/inhuman-8.4.sh doctor
~~~

~~~bash
sudo bash /root/inhuman-8.4.sh rollback
~~~
