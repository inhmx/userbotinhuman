# Contributing to Inhuman

Start with a small, reproducible change. For a module idea, include sample input, expected output and whether it needs an AI provider. Synthetic conversations only, please.

## Local development

Use Linux with Python 3.12 or 3.13, ffmpeg and DejaVu Sans. No Telegram account or paid API credentials are required for these tests.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -B test_local.py
python -B test_flows.py
python -B check_project.py
```

| File | Responsibility |
|---|---|
| assistant.py | Telegram event routing, SQLite, job lifecycle |
| inlineui.py, richui.py | Inline session binding and escaped Rich Messages |
| replyhub.py, turns.py | Per-chat routing, answer formatting and timing |
| manager.py, monitor.py | Provider configuration, catalogs and probes |
| modules.py, examples/ | Recipe validation, preview and execution |
| alerts.py | Notifications and moderation |
| hostops.py | System metrics and confirmed maintenance |
| build.py, header, footer | Assembly, deployment, backup and rollback |

Keep the runtime file list in build.py current. Update every locale in setup.json when changing prompts. Append new languages to preserve menu numbers. Add a matching guide in docs and link it from each language selector. Run python check_project.py. Use a disposable numeric ID for build tests. A generated installer is private. Never commit it.

## Before opening a pull request

Add a regression test, update the relevant guide, and describe what you actually ran. For a new callback, cover non-owner taps, stale actions and chat scope. For a new module operation, include invalid input and a minimal example. For a database change, explain compatibility with the previous version and rollback. Contributions are covered by the [MIT license](LICENSE).
