"""Lanceur multiplateforme de PEP Extractor (macOS, Linux, Windows).

Usage : python3 lancer.py   (Windows : py -3.12 lancer.py, ou double-clic sur « Lancer PEP Extractor.bat »)

1. crée l'environnement .venv avec ce Python (3.11 ou 3.12) et installe requirements.txt si besoin ;
2. lit le fichier .env s'il existe (voir .env.example) ;
3. démarre le serveur local sur 127.0.0.1 et ouvre le navigateur. Ctrl+C arrête l'application.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
VPY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
REQ = ROOT / "requirements.txt"
MARK = VENV / ".pep_requirements.sha256"


def fail(msg: str) -> None:
    print(msg)
    sys.exit(1)


def load_env() -> dict:
    env = dict(os.environ)
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text("utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def install() -> None:
    digest = hashlib.sha256(REQ.read_bytes()).hexdigest()
    if VPY.exists() and MARK.exists() and MARK.read_text().strip() == digest:
        return
    print("Installation des composants (quelques minutes, connexion Internet requise)…")
    if not VPY.exists():
        if sys.version_info[:2] not in ((3, 11), (3, 12)):
            fail(f"Python 3.11 ou 3.12 requis pour créer l'environnement (celui-ci : {sys.version.split()[0]}).")
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
    subprocess.run([str(VPY), "-m", "pip", "install", "-q", "--upgrade", "pip"], check=True)
    subprocess.run([str(VPY), "-m", "pip", "install", "-r", str(REQ)], check=True)
    MARK.write_text(digest)


def is_up(url: str) -> bool:
    try:
        urllib.request.urlopen(url + "api/etat", timeout=1)
        return True
    except Exception:
        return False


def main() -> None:
    try:
        install()
    except subprocess.CalledProcessError:
        fail("L'installation a échoué (voir les messages ci-dessus).")
    env = load_env()
    port = env.setdefault("PEP_PORT", "8756")
    url = f"http://127.0.0.1:{port}/"
    if is_up(url):
        print(f"PEP Extractor est déjà démarré : {url}")
        webbrowser.open(url)
        return
    if sys.platform != "darwin":
        print("Attention : hors macOS, les pages sans couche texte (OCR) ne sont pas lues ; ces fiches finissent en erreur.")
    print(f"Démarrage sur {url} (laissez cette fenêtre ouverte ; Ctrl+C pour arrêter)…")

    def open_when_ready():
        for _ in range(120):
            if is_up(url):
                webbrowser.open(url)
                return
            time.sleep(1)
        print("Le serveur ne répond pas après 2 minutes.")

    if env.get("PEP_NO_BROWSER") != "1":
        threading.Thread(target=open_when_ready, daemon=True).start()
    try:
        sys.exit(subprocess.call([str(VPY), "-m", "pep_extractor.server"], cwd=ROOT, env=env))
    except KeyboardInterrupt:
        print("\nArrêt de PEP Extractor.")


if __name__ == "__main__":
    main()
