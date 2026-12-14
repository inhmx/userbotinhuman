# Inhuman · Kendi sunucunda çalışan kişisel Telegram asistanı

<p align="center"><a href="../README.md">Русский</a> · <a href="en.md">English</a> · <a href="es.md">Español</a> · <a href="pt-br.md">Português (Brasil)</a> · <a href="de.md">Deutsch</a> · <a href="uk.md">Українська</a> · <a href="tr.md">Türkçe</a> · <a href="id.md">Bahasa Indonesia</a> · <a href="zh.md">简体中文</a> · <a href="ar.md">العربية</a></p>

Bir mesajı yerel olarak özetlemek için `.brief` ile yanıtla. `.todo Teklifi incele` ile görev ekle. İki işlem için de yapay zekâ anahtarı gerekmez.

## Kurulum

Ubuntu 24.04 üzerinde systemd, Python 3, sudo, curl ve tar bulunan bir terminal aç. Sayısal Telegram kimliğini, API ID, API Hash ve ayrı bir botun anahtarını hazırla. /setinline özelliğini aç ve bot sohbetinde Başlat düğmesine dokun.

[Telegram API](https://my.telegram.org) · [BotFather](https://t.me/BotFather) · [install.sh](../install.sh) · [MIT](../LICENSE)

**7** veya **tr** seç. Kurulum dilin kaydedilir. Bot menüleri Rusçadır. Komut main dalını indirir ve kurulumu root olarak çalıştırır. Önce kodu incele.

~~~bash
( set -eo pipefail; d=$(mktemp -d); trap 'rm -rf -- "$d"' EXIT; curl -fsSL https://codeload.github.com/inhmx/userbotinhuman/tar.gz/refs/heads/main | tar -xz -C "$d" --strip-components=1; sudo bash "$d/install.sh" )
~~~

## İlk adımlar

- `.menu` — Bu sohbette menüyü aç
- `.ping` — Telegram gecikmesi
- `.today` — Bugünün görevleri
- `.providers` — Yapay zekâ sağlayıcısı bağla
- `.health` — Modeller ve testler

## Modüller

Aşağıdaki satırı Kayıtlı Mesajlar sohbetine gönder. Adımları kontrol et, «Установить» düğmesine dokun ve tekrarları kaldırmak için listeyi `.x_tidy` ile yanıtla.

~~~text
.modlink https://github.com/inhmx/userbotinhuman/blob/main/examples/tidy.py
~~~

[tidy.py](../examples/tidy.py) · [JSON](../examples/topics.json) · [Module API · EN](modules.md#english)

## Gizlilik ve bakım

Grup üyeleri sorularını ve yanıtlarını görebilir. Yapay zekâ testleri ücretli olabilir. Silinen mesaj bildirimleri varsayılan olarak açıktır. Kapatmak için `.notify` kullan. Anahtarları veya oturum dosyalarını paylaşma.

Güncellemek için kurulum komutunu tekrarla. Aşağıdaki ilk satır durumu denetler, ikincisi önceki kodu geri yükler.

~~~bash
sudo bash /root/inhuman-8.4.sh doctor
~~~

~~~bash
sudo bash /root/inhuman-8.4.sh rollback
~~~
