#!/bin/zsh
# Double-cliquez sur ce fichier pour démarrer PEP Extractor.
cd "$(dirname "$0")" || exit 1
[ -f .env ] && { set -a; . ./.env; set +a; }
PORT=${PEP_PORT:-8756}
echo "────────────────────────────────────────────"
echo "  PEP Extractor"
echo "────────────────────────────────────────────"
if [ ! -x .venv/bin/python ]; then
  echo "Première utilisation : installation des composants (quelques minutes, connexion Internet requise)…"
  PY=""
  for c in /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.11 /usr/local/bin/python3.12 /usr/local/bin/python3.11 python3.12 python3.11; do
    if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
  done
  if [ -z "$PY" ]; then
    echo "Python 3.11 ou 3.12 est introuvable. Installez-le (https://www.python.org/downloads/ ou « brew install python@3.12 ») puis relancez."
    read -r "?Appuyez sur Entrée pour fermer."; exit 1
  fi
  "$PY" -m venv .venv && .venv/bin/pip -q install --upgrade pip && .venv/bin/pip install -r requirements.txt || {
    echo "L'installation a échoué."; read -r "?Appuyez sur Entrée pour fermer."; exit 1; }
fi
if curl -s -o /dev/null "http://127.0.0.1:$PORT/api/etat"; then
  echo "PEP Extractor est déjà démarré : ouverture du navigateur."
  open "http://127.0.0.1:$PORT/"; exit 0
fi
echo "Démarrage… (laissez cette fenêtre ouverte pendant l'utilisation ; fermez-la pour arrêter l'application)"
( for i in {1..60}; do sleep 1; curl -s -o /dev/null "http://127.0.0.1:$PORT/api/etat" && { open "http://127.0.0.1:$PORT/"; break; }; done ) &
PEP_PORT=$PORT exec .venv/bin/python -m pep_extractor.server
