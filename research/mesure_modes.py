"""Exécute les modes « complet » et « rapide » sur un dossier de PDF, chacun dans un dossier temporaire isolé.

Usage (depuis la racine du dépôt) :
    .venv/bin/python research/mesure_modes.py --corpus corpus/pdfs --out research/results/mesure_AAAA-MM-JJ

- Chaque mode part d'un cache vide qui lui est propre : aucun résultat déjà calculé (ni la base locale
  `donnees/`) n'est lu ou modifié.
- Les PDF sont traités l'un après l'autre (pas en parallèle) pour que les durées soient comparables.
- Sortie : <out>/<mode>/<fichier>.json (résultat complet) et <out>/durees.json. Le dossier de sortie doit rester
  hors de Git (research/results/ est ignoré) : il contient des données dérivées du corpus.
"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pep_extractor.pipeline import ENGINE_VERSION, process_pdf  # noqa: E402


def run(corpus: Path, out: Path, modes: list[str]) -> dict:
    pdfs = sorted(p for p in corpus.iterdir() if p.suffix.lower() == ".pdf")
    durees = {"moteur": ENGINE_VERSION, "machine": f"{platform.system()} {platform.machine()}",
              "python": platform.python_version(), "n_pdf": len(pdfs), "modes": {}}
    for mode in modes:
        work = Path(tempfile.mkdtemp(prefix=f"pep_mesure_{mode}_"))
        cache = work / "cache"  # vide au départ, propre à ce mode
        (out / mode).mkdir(parents=True, exist_ok=True)
        per = {}
        t_all = time.perf_counter()
        for pdf in pdfs:
            t0 = time.perf_counter()
            res = process_pdf(pdf, cache, fast=(mode == "rapide"))
            dt = time.perf_counter() - t0
            per[pdf.name] = round(dt, 2)
            (out / mode / f"{pdf.name}.json").write_text(json.dumps(res, ensure_ascii=False), "utf-8")
            print(f"[{mode}] {pdf.name} {dt:.1f} s  statut={res['statut']}", flush=True)
        durees["modes"][mode] = {"total_s": round(time.perf_counter() - t_all, 1), "par_pdf_s": per,
                                 "cache_isole": str(cache)}
        shutil.rmtree(work, ignore_errors=True)
    (out / "durees.json").write_text(json.dumps(durees, ensure_ascii=False, indent=1), "utf-8")
    return durees


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--modes", default="complet,rapide")
    a = ap.parse_args()
    d = run(a.corpus, a.out, [m.strip() for m in a.modes.split(",") if m.strip()])
    for m, x in d["modes"].items():
        print(f"{m}: {x['total_s']} s pour {d['n_pdf']} PDF")


if __name__ == "__main__":
    main()
