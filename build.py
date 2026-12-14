import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser(description="Собрать персональный установщик")
parser.add_argument("--owner-id", type=int, required=True)
parser.add_argument("--language", choices=["ru", "en"], default="ru")
args = parser.parse_args()
owner = args.owner_id
if not 0 < owner < 2**52:
    parser.error("Нужен числовой Telegram ID владельца")

out = Path("header").read_text()
for f in (
    "assistant.py",
    "turns.py",
    "bridge.py",
    "install_cli.py",
    "alerts.py",
    "replyhub.py",
    "modules.py",
    "bootstrap.py",
    "monitor.py",
    "hostops.py",
    "doctor.py",
    "manager.py",
    "keyform.html",
    "inlineui.py",
    "kaminet.py",
    "deliverables.py",
    "desk.py",
    "richui.py",
    "test_flows.py",
    "requirements.txt",
    "test_local.py",
    "dmgtg.service",
    "README.md",
    "Commands-RU.md",
    "config.example.json",
    "providers.example.json",
):
    out += f"cat > {f} <<'DMG_END'\n" + Path(f).read_text() + "DMG_END\n"
out = out.replace("OWNER = 0  # configured on build", "OWNER = " + str(owner))
out = out.replace('"owner_id": 0,', '"owner_id": ' + str(owner) + ",")
target = Path("inhuman-8.4.sh")
out += Path("footer").read_text()
if args.language == "en":
    out = out.replace('INSTALL_LANGUAGE = "ru"', 'INSTALL_LANGUAGE = "en"')
    for source, translation in json.loads(Path("setup-en.json").read_text()).items():
        if source not in out:
            raise ValueError(f"Unknown setup message: {source}")
        out = out.replace(source, translation)
target.write_text(out)
target.chmod(0o700)
