"""Offline checks for examples, local documentation links and installer assembly."""

import asyncio
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree

import assistant as app

root = Path(__file__).resolve().parent


async def examples():
    for path in sorted((root / "examples").iterdir()):
        parse = (
            app.modules.python_recipe if path.suffix == ".py" else app.modules.decode
        )
        module = parse(app, path.read_bytes())
        if module["id"] == "x_tidy":
            result = await app.modules.execute(app, module, 1, " Чай\nКофе\nЧай")
            assert result == "• Чай\n• Кофе"
        print("OK", path.name)


def check():
    asyncio.run(examples())
    ElementTree.parse(root / "docs/cover.svg")
    for doc in [*root.glob("*.md"), *(root / "docs").glob("*.md")]:
        for link in re.findall(r"\]\(([^ )]+)\)", doc.read_text()):
            if link.startswith(("https://", "http://", "#")):
                continue
            assert (doc.parent / link.split("#")[0]).exists(), (doc, link)
    subprocess.run(["bash", "-n", "install.sh"], check=True, cwd=root)
    catalog = json.loads((root / "setup.json").read_text())
    for i, (lang, messages) in enumerate(catalog.items(), 1):
        assert messages.keys() == catalog["ru"].keys()
        assert all(isinstance(v, str) and v.strip() for v in messages.values())
        guide = root / "README.md" if lang == "ru" else root / "docs" / (lang + ".md")
        for code in catalog:
            assert catalog[code]["name"] in guide.read_text()
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            for path in root.iterdir():
                if path.is_file() and path.suffix in (
                    "",
                    ".py",
                    ".md",
                    ".html",
                    ".json",
                    ".service",
                    ".txt",
                ):
                    (folder / path.name).write_bytes(path.read_bytes())
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "build.py",
                    "--owner-id",
                    "123456789",
                    "--language",
                    lang,
                ],
                cwd=folder,
                check=True,
            )
            installer = folder / "inhuman-8.4.sh"
            subprocess.run(["bash", "-n", installer], check=True)
            subprocess.run(["bash", installer, "extract"], cwd=folder, check=True)
            code = (folder / "dmgtg-source/assistant.py").read_text()
            assert f'INSTALL_LANGUAGE = "{lang}"' in code
            assert "OWNER = 123456789\n" in code
            assert messages["api_id"] in code
            assert messages["ready"] in installer.read_text()
            expected = installer.read_bytes()
            installer.unlink()
            result = subprocess.run(
                [sys.executable, "-I", "build.py", "--interactive"],
                input=f"{i}\n123456789\n",
                text=True,
                capture_output=True,
                check=True,
                cwd=folder,
            )
            assert messages["owner"] in result.stdout
            assert installer.read_bytes() == expected
            compile(code, "assistant.py", "exec")
            print("OK", lang)


if __name__ == "__main__":
    check()
