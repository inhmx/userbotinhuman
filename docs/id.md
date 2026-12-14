# Inhuman · Asisten Telegram pribadi di server sendiri

<p align="center"><a href="../README.md">Русский</a> · <a href="en.md">English</a> · <a href="es.md">Español</a> · <a href="pt-br.md">Português (Brasil)</a> · <a href="de.md">Deutsch</a> · <a href="uk.md">Українська</a> · <a href="tr.md">Türkçe</a> · <a href="id.md">Bahasa Indonesia</a> · <a href="zh.md">简体中文</a> · <a href="ar.md">العربية</a></p>

Balas pesan dengan `.brief` untuk meringkasnya secara lokal. Tambahkan tugas dengan `.todo Periksa anggaran`. Keduanya tidak memerlukan kunci AI.

## Instalasi

Buka terminal Ubuntu 24.04 dengan systemd, Python 3, sudo, curl dan tar. Siapkan ID Telegram numerik, API ID, API Hash dan token bot khusus. Aktifkan /setinline dan tekan Mulai di obrolan bot.

[Telegram API](https://my.telegram.org) · [BotFather](https://t.me/BotFather) · [install.sh](../install.sh) · [MIT](../LICENSE)

Pilih **8** atau **id**. Pilihan bahasa disimpan. Menu bot berbahasa Rusia. Perintah ini mengunduh cabang main dan menjalankan instalasi sebagai root. Periksa kode terlebih dahulu.

~~~bash
( set -eo pipefail; d=$(mktemp -d); trap 'rm -rf -- "$d"' EXIT; curl -fsSL https://codeload.github.com/inhmx/userbotinhuman/tar.gz/refs/heads/main | tar -xz -C "$d" --strip-components=1; sudo bash "$d/install.sh" )
~~~

## Langkah awal

- `.menu` — Panel di obrolan saat ini
- `.ping` — Latensi Telegram
- `.today` — Tugas hari ini
- `.providers` — Hubungkan penyedia AI
- `.health` — Model dan pengujian

## Modul

Kirim baris berikut ke Pesan Tersimpan. Periksa langkahnya, tekan «Установить», lalu balas daftar dengan `.x_tidy` untuk menghapus baris ganda.

~~~text
.modlink https://github.com/inhmx/userbotinhuman/blob/main/examples/tidy.py
~~~

[tidy.py](../examples/tidy.py) · [JSON](../examples/topics.json) · [Module API · EN](modules.md#english)

## Privasi dan pemeliharaan

Di grup, orang lain dapat melihat pertanyaan dan jawaban. Pengujian AI bisa dikenai biaya. Notifikasi pesan terhapus aktif secara bawaan. Matikan melalui `.notify`. Jangan publikasikan kunci atau berkas sesi.

Ulangi perintah instalasi untuk memperbarui. Baris pertama di bawah menjalankan diagnostik dan baris kedua mengembalikan kode sebelumnya.

~~~bash
sudo bash /root/inhuman-8.4.sh doctor
~~~

~~~bash
sudo bash /root/inhuman-8.4.sh rollback
~~~
