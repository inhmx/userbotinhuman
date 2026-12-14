"""Получает один исполняемый файл из официального npm-пакета, без запуска npm-скриптов."""

import base64
import hashlib
import json
import platform
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

REG = "https://registry.npmjs.org/"


class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kw):
        raise ValueError("redirect")


def fetch(url):
    if (
        not url.startswith(REG)
        or urllib.parse.urlsplit(url).netloc != "registry.npmjs.org"
    ):
        raise ValueError("registry")
    return urllib.request.build_opener(Direct()).open(url, timeout=20)


def meta(path):
    with fetch(REG + path) as req:
        return json.loads(req.read(2 * 1024**2))


def install():
    arch = {"x86_64": "x64", "aarch64": "arm64"}[platform.machine()]
    parent = meta("@openai%2fcodex/latest")
    dep = "@openai/codex-linux-" + arch
    spec = parent.get("optionalDependencies", {}).get(dep, "")
    match = re.fullmatch(r"npm:@openai/codex@([A-Za-z0-9._-]+)", spec)
    if match:
        data = meta("@openai%2fcodex/" + match[1])
    elif re.fullmatch(r"[0-9][A-Za-z0-9._-]*", spec):
        data = meta(dep.replace("/", "%2f") + "/" + spec)
    else:
        raise ValueError("platform")
    if data["name"] not in (dep, "@openai/codex"):
        raise ValueError("package")
    dist = data["dist"]
    h = hashlib.sha512()
    with tempfile.TemporaryFile() as f, fetch(dist["tarball"]) as req:
        while b := req.read(262144):
            f.write(b)
            h.update(b)
            if f.tell() > 350 * 1024**2:
                raise ValueError("size")
        if "sha512-" + base64.b64encode(h.digest()).decode() != dist["integrity"]:
            raise ValueError("integrity")
        f.seek(0)
        with tarfile.open(fileobj=f, mode="r:gz") as archive:
            for info in archive:
                if (
                    info.name.endswith("/codex")
                    and info.isfile()
                    and 1000000 < info.size < 650 * 1024**2
                ):
                    with (
                        archive.extractfile(info) as inp,
                        Path("codex").open("xb") as out,
                    ):
                        shutil.copyfileobj(inp, out)
                    Path("codex").chmod(0o755)
                    print("Codex CLI ·", parent["version"])
                    return
    raise ValueError("missing")


if __name__ == "__main__":
    try:
        install()
    except Exception as exc:  # noqa: BLE001
        print("Codex CLI недоступен ·", type(exc).__name__)
        sys.exit(1)
