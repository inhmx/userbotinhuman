# Inhuman · Asistente personal de Telegram en tu propio servidor

<p align="center"><a href="../README.md">Русский</a> · <a href="en.md">English</a> · <a href="es.md">Español</a> · <a href="pt-br.md">Português (Brasil)</a> · <a href="de.md">Deutsch</a> · <a href="uk.md">Українська</a> · <a href="tr.md">Türkçe</a> · <a href="id.md">Bahasa Indonesia</a> · <a href="zh.md">简体中文</a> · <a href="ar.md">العربية</a></p>

Responde a un mensaje con `.brief` para resumirlo localmente. Usa `.todo Revisar el presupuesto` para guardar una tarea. No necesitas una clave de IA para estas funciones.

## Instalación

Usa una terminal en Ubuntu 24.04 con systemd, Python 3, sudo, curl y tar. Prepara tu ID numérico de Telegram, API ID, API Hash y el token de un bot exclusivo. Activa /setinline y pulsa Iniciar en el chat del bot.

[Telegram API](https://my.telegram.org) · [BotFather](https://t.me/BotFather) · [install.sh](../install.sh) · [MIT](../LICENSE)

Elige **3** o **es**. El instalador recuerda tu elección. Los menús del bot están en ruso. La orden descarga la rama main y ejecuta el instalador como root. Revisa el código antes de usarlo.

~~~bash
( set -eo pipefail; d=$(mktemp -d); trap 'rm -rf -- "$d"' EXIT; curl -fsSL https://codeload.github.com/inhmx/userbotinhuman/tar.gz/refs/heads/main | tar -xz -C "$d" --strip-components=1; sudo bash "$d/install.sh" )
~~~

## Primeros pasos

- `.menu` — Panel en el chat actual
- `.ping` — Latencia de Telegram
- `.today` — Tareas del día
- `.providers` — Conectar un proveedor de IA
- `.health` — Resumen de modelos y pruebas

## Módulos

Abre Mensajes guardados y envía la línea siguiente. Revisa los pasos, pulsa «Установить» y responde a una lista con `.x_tidy` para eliminar duplicados.

~~~text
.modlink https://github.com/inhmx/userbotinhuman/blob/main/examples/tidy.py
~~~

[tidy.py](../examples/tidy.py) · [JSON](../examples/topics.json) · [Module API · EN](modules.md#english)

## Privacidad y mantenimiento

En grupos, los demás ven tus consultas y respuestas. Las pruebas de IA pueden tener coste. Las alertas de mensajes eliminados están activadas por defecto. Desactívalas con `.notify`. Nunca publiques tus claves ni tu sesión.

Repite el comando para actualizar. El primer comando de abajo muestra el diagnóstico y el segundo restaura el código anterior.

~~~bash
sudo bash /root/inhuman-8.4.sh doctor
~~~

~~~bash
sudo bash /root/inhuman-8.4.sh rollback
~~~
