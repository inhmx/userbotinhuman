import argparse
import json
from pathlib import Path

catalog = json.loads(Path("setup.json").read_text(encoding="utf-8"))
codes = list(catalog)
parser = argparse.ArgumentParser(description="Build a personal Inhuman installer")
parser.add_argument("--owner-id")
parser.add_argument("--interactive", action="store_true")
parser.add_argument("--language", default="")
args = parser.parse_args()
lang = args.language.lower().replace("_", "-")
if args.interactive and not lang:
    print("\nInhuman · 8.4  /  Setup language")
    for number, code in enumerate(codes, 1):
        print(f"  {number:2}  {catalog[code]['name']}  [{code}]")
    lang = input("› [1] ").strip().lower().replace("_", "-")
lang = {"pt": "pt-br", "zh-cn": "zh", "zh-hans": "zh", "ua": "uk"}.get(lang, lang)
if lang in [str(i) for i in range(1, len(codes) + 1)]:
    lang = codes[int(lang) - 1]
lang = lang or "ru"
if lang not in catalog:
    parser.error("Choose / Выбери: " + ", ".join(codes))
text = catalog[lang]
raw = args.owner_id
if raw is None and args.interactive:
    print(text["notice"])
    raw = input(text["owner"] + ": ").strip()
if (
    not raw
    or len(raw) > 16
    or not raw.isascii()
    or not raw.isdecimal()
    or not 0 < int(raw) < 2**52
):
    parser.error(text["invalid"])
owner = int(raw)


def localize(source, shell=False):
    for key, original in catalog["ru"].items():
        if key in ("name", "notice", "owner", "invalid") or original not in source:
            continue
        translation = text[key]
        if shell:
            import shlex

            source = source.replace("'" + original + "'", shlex.quote(translation))
        else:
            source = source.replace(
                json.dumps(original, ensure_ascii=False),
                json.dumps(translation, ensure_ascii=False),
            )
    return source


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
    value = Path(f).read_text(encoding="utf-8")
    if f == "assistant.py":
        value = value.replace('INSTALL_LANGUAGE = "ru"', f'INSTALL_LANGUAGE = "{lang}"')
        value = value.replace(
            "OWNER = 0  # configured on build", "OWNER = " + str(owner)
        )
        value = localize(value)
        compile(value, f, "exec")
    if f == "config.example.json":
        value = value.replace('"owner_id": 0,', '"owner_id": ' + str(owner) + ",")
    out += f"cat > {f} <<'DMG_END'\n" + value + "DMG_END\n"
target = Path("inhuman-8.4.sh")
out += localize(Path("footer").read_text(), shell=True)
target.write_text(out, encoding="utf-8")
target.chmod(0o700)
