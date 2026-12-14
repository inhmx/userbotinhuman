# Inhuman · مساعد Telegram شخصي على خادمك

<p align="center"><a href="../README.md">Русский</a> · <a href="en.md">English</a> · <a href="es.md">Español</a> · <a href="pt-br.md">Português (Brasil)</a> · <a href="de.md">Deutsch</a> · <a href="uk.md">Українська</a> · <a href="tr.md">Türkçe</a> · <a href="id.md">Bahasa Indonesia</a> · <a href="zh.md">简体中文</a> · <a href="ar.md">العربية</a></p>

ردّ على رسالة بالأمر `.brief` لتلخيصها محليًا. أضف مهمة بالأمر `.todo مراجعة الميزانية`. لا تحتاج أي من الميزتين إلى مفتاح ذكاء اصطناعي.

## التثبيت

افتح طرفية على Ubuntu 24.04 مع systemd وPython 3 وsudo وcurl وtar. جهّز معرّف Telegram الرقمي وبيانات API ID وAPI Hash ورمز بوت مخصص. فعّل /setinline واضغط على «بدء» في محادثة البوت.

[Telegram API](https://my.telegram.org) · [BotFather](https://t.me/BotFather) · [install.sh](../install.sh) · [MIT](../LICENSE)

اختر **10** أو **ar**. سيتذكر المثبّت اختيارك. قوائم البوت باللغة الروسية. ينزّل الأمر الفرع main ويشغّل المثبّت بصلاحيات root. راجع الشيفرة أولًا.

~~~bash
( set -eo pipefail; d=$(mktemp -d); trap 'rm -rf -- "$d"' EXIT; curl -fsSL https://codeload.github.com/inhmx/userbotinhuman/tar.gz/refs/heads/main | tar -xz -C "$d" --strip-components=1; sudo bash "$d/install.sh" )
~~~

## الخطوات الأولى

- `.menu` — فتح اللوحة في المحادثة الحالية
- `.ping` — زمن استجابة Telegram
- `.today` — مهام اليوم
- `.providers` — ربط مزوّد ذكاء اصطناعي
- `.health` — النماذج والاختبارات

## الوحدات

أرسل السطر التالي إلى الرسائل المحفوظة. راجع الخطوات واضغط «Установить» ثم ردّ على قائمة بالأمر `.x_tidy` لإزالة الأسطر المكررة.

~~~text
.modlink https://github.com/inhmx/userbotinhuman/blob/main/examples/tidy.py
~~~

[tidy.py](../examples/tidy.py) · [JSON](../examples/topics.json) · [Module API · EN](modules.md#english)

## الخصوصية والصيانة

يرى أعضاء المجموعة أسئلتك وإجاباتك. قد تترتب رسوم على اختبارات الذكاء الاصطناعي. تنبيهات حذف الرسائل مفعّلة افتراضيًا. استخدم `.notify` لتعطيلها. لا تنشر مفاتيحك أو ملفات الجلسات.

للتحديث أعد تنفيذ أمر التثبيت. الأمر الأول أدناه للتشخيص، والثاني لاستعادة الإصدار السابق من الشيفرة.

~~~bash
sudo bash /root/inhuman-8.4.sh doctor
~~~

~~~bash
sudo bash /root/inhuman-8.4.sh rollback
~~~
