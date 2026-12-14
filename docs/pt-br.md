# Inhuman · Assistente pessoal do Telegram no seu servidor

<p align="center"><a href="../README.md">Русский</a> · <a href="en.md">English</a> · <a href="es.md">Español</a> · <a href="pt-br.md">Português (Brasil)</a> · <a href="de.md">Deutsch</a> · <a href="uk.md">Українська</a> · <a href="tr.md">Türkçe</a> · <a href="id.md">Bahasa Indonesia</a> · <a href="zh.md">简体中文</a> · <a href="ar.md">العربية</a></p>

Responda a uma mensagem com `.brief` para gerar um resumo local. Use `.todo Revisar orçamento` para salvar uma tarefa. Nenhum dos dois recursos exige uma chave de IA.

## Instalação

Use um terminal no Ubuntu 24.04 com systemd, Python 3, sudo, curl e tar. Tenha seu ID numérico do Telegram, API ID, API Hash e o token de um bot exclusivo. Ative /setinline e toque em Iniciar na conversa com o bot.

[Telegram API](https://my.telegram.org) · [BotFather](https://t.me/BotFather) · [install.sh](../install.sh) · [MIT](../LICENSE)

Escolha **4** ou **pt-br**. O instalador guarda sua escolha. Os menus do bot estão em russo. O comando baixa a versão da branch main e executa o instalador como root. Confira o código antes de executar.

~~~bash
( set -eo pipefail; d=$(mktemp -d); trap 'rm -rf -- "$d"' EXIT; curl -fsSL https://codeload.github.com/inhmx/userbotinhuman/tar.gz/refs/heads/main | tar -xz -C "$d" --strip-components=1; sudo bash "$d/install.sh" )
~~~

## Primeiros passos

- `.menu` — Painel na conversa atual
- `.ping` — Latência do Telegram
- `.today` — Tarefas do dia
- `.providers` — Conectar um provedor de IA
- `.health` — Modelos e testes

## Módulos

Envie a linha abaixo em Mensagens Salvas. Confira as etapas, toque em «Установить» e responda a uma lista com `.x_tidy` para remover repetições.

~~~text
.modlink https://github.com/inhmx/userbotinhuman/blob/main/examples/tidy.py
~~~

[tidy.py](../examples/tidy.py) · [JSON](../examples/topics.json) · [Module API · EN](modules.md#english)

## Privacidade e manutenção

Em grupos, outras pessoas podem ver perguntas e respostas. Testes de IA podem gerar cobranças. Os alertas de exclusão vêm ativados. Use `.notify` para desativá-los. Nunca publique chaves ou sessões.

Repita o comando para atualizar. A primeira linha abaixo executa o diagnóstico e a segunda restaura o código anterior.

~~~bash
sudo bash /root/inhuman-8.4.sh doctor
~~~

~~~bash
sudo bash /root/inhuman-8.4.sh rollback
~~~
