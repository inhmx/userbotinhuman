# Inhuman · Особистий помічник Telegram на твоєму сервері

<p align="center"><a href="../README.md">Русский</a> · <a href="en.md">English</a> · <a href="es.md">Español</a> · <a href="pt-br.md">Português (Brasil)</a> · <a href="de.md">Deutsch</a> · <a href="uk.md">Українська</a> · <a href="tr.md">Türkçe</a> · <a href="id.md">Bahasa Indonesia</a> · <a href="zh.md">简体中文</a> · <a href="ar.md">العربية</a></p>

Відповідай на повідомлення командою `.brief`, щоб отримати стислий виклад локально. Створи завдання командою `.todo Перевірити кошторис`. Для обох функцій ключ ШІ не потрібен.

## Встановлення

Відкрий термінал в Ubuntu 24.04 із systemd, Python 3, sudo, curl і tar. Підготуй числовий Telegram ID, API ID, API Hash і токен окремого бота. Увімкни /setinline та натисни «Старт» у чаті бота.

[Telegram API](https://my.telegram.org) · [BotFather](https://t.me/BotFather) · [install.sh](../install.sh) · [MIT](../LICENSE)

Обери **6** або **uk**. Майстер запам’ятає вибір. Меню бота російською. Команда завантажує гілку main і запускає встановлення від root. Спочатку переглянь код.

~~~bash
( set -eo pipefail; d=$(mktemp -d); trap 'rm -rf -- "$d"' EXIT; curl -fsSL https://codeload.github.com/inhmx/userbotinhuman/tar.gz/refs/heads/main | tar -xz -C "$d" --strip-components=1; sudo bash "$d/install.sh" )
~~~

## Перші кроки

- `.menu` — Панель у поточному чаті
- `.ping` — Затримка Telegram
- `.today` — Завдання на сьогодні
- `.providers` — Підключення провайдера ШІ
- `.health` — Моделі та перевірки

## Модулі

Надішли рядок нижче до «Збережених повідомлень». Перевір кроки, натисни «Установить» і відповідай на список командою `.x_tidy`, щоб прибрати повтори.

~~~text
.modlink https://github.com/inhmx/userbotinhuman/blob/main/examples/tidy.py
~~~

[tidy.py](../examples/tidy.py) · [JSON](../examples/topics.json) · [Module API · EN](modules.md#english)

## Приватність і обслуговування

У групі інші бачать запитання та відповіді. Тести ШІ можуть бути платними. Сповіщення про видалення ввімкнено за замовчуванням. Вимкни їх через `.notify`. Не публікуй ключі та файли сеансу.

Для оновлення повтори команду встановлення. Перший рядок нижче запускає діагностику, другий повертає попередній код.

~~~bash
sudo bash /root/inhuman-8.4.sh doctor
~~~

~~~bash
sudo bash /root/inhuman-8.4.sh rollback
~~~
