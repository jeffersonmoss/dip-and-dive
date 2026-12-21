"""The page the installer opens: how to add the extension to Chrome. Served without the key (see server._welcome)."""
import html
import os
import sys

from . import osdep

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "welcome")
FILES = {"/welcome": "welcome.html", "/welcome/": "welcome.html", "/welcome/icon.png": "icon.png"}


def load(name):
    with open(os.path.join(HERE, name), "rb") as f:
        body = f.read()
    if name.endswith(".png"):
        return body, "image/png"
    folder = os.path.join(osdep.user_dir(), "Extension")
    body = (body.decode("utf-8").replace("{{FOLDER}}", html.escape(folder))
            .replace("{{QUEUE}}", html.escape(os.path.join(osdep.user_dir(), "Queue")))
            .replace("{{FILES}}", "File Explorer" if osdep.WINDOWS else "Finder" if sys.platform == "darwin" else "your file manager"))
    return body.encode("utf-8"), "text/html; charset=utf-8"
