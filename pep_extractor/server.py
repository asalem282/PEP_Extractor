"""Application locale PEP Extractor : serveur web sur cet ordinateur uniquement (127.0.0.1)."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

import pymupdf
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel

from .exports import export_all
from .pipeline import process_pdf
from .review import orphan_validations, review_rows
from .store import Store

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("PEP_DATA_DIR", ROOT / "donnees"))
EXPORTS = Path(os.environ.get("PEP_EXPORT_DIR", ROOT / "exports"))
EXPORTS.mkdir(parents=True, exist_ok=True)
store = Store(DATA)
app = FastAPI(title="PEP Extractor")


# ----------------------------------------------------------------------------- traitement en arrière-plan

class Worker:
    def __init__(self):
        self.lock = threading.Lock()
        self.thread: threading.Thread | None = None
        self.state = {"actif": False, "total": 0, "faits": 0, "courant": "", "etape": "", "debut": None,
                      "arret_demande": False, "mode": "complet", "derniere_duree": None, "erreurs": 0}

    def start(self, ids: list[int], fast: bool) -> bool:
        with self.lock:
            if self.state["actif"]:
                return False
            self.state.update({"actif": True, "total": len(ids), "faits": 0, "courant": "", "etape": "", "erreurs": 0,
                               "debut": time.time(), "arret_demande": False, "mode": "rapide" if fast else "complet"})
            self.thread = threading.Thread(target=self._run, args=(ids, fast), daemon=True)
            self.thread.start()
            return True

    def _run(self, ids: list[int], fast: bool):
        try:
            for doc_id in ids:
                if self.state["arret_demande"]:
                    break
                d = store.get(doc_id)
                if not d:
                    self.state["faits"] += 1
                    continue
                self.state["courant"], self.state["etape"] = d["filename"], "Ouverture"
                store.set_status(doc_id, "en cours")
                t0 = time.time()
                try:
                    if not Path(d["path"]).exists():
                        raise FileNotFoundError("fichier introuvable : " + d["path"])
                    res = process_pdf(d["path"], store.cache, progress=lambda m: self.state.update({"etape": m}), fast=fast)
                    store.save_result(doc_id, res)
                    if res["statut"] == "erreur":
                        self.state["erreurs"] += 1
                except Exception as e:  # ne jamais interrompre le lot pour une fiche
                    self.state["erreurs"] += 1
                    store.set_status(doc_id, "erreur", f"{e}"[:300])
                    (store.results / f"{doc_id}.error.txt").write_text(traceback.format_exc(), "utf-8")
                self.state["derniere_duree"] = round(time.time() - t0, 1)
                self.state["faits"] += 1
        finally:
            self.state.update({"actif": False, "courant": "", "etape": ""})


worker = Worker()


# ----------------------------------------------------------------------------- API

class Ids(BaseModel):
    ids: list[int] | None = None
    mode: str = "complet"


class FolderReq(BaseModel):
    path: str
    recursive: bool = True


@app.get("/", response_class=HTMLResponse)
def index():
    return HTMLResponse((ROOT / "pep_extractor" / "static" / "index.html").read_text("utf-8"),
                        headers={"Cache-Control": "no-store"})


@app.get("/api/etat")
def etat():
    s = dict(worker.state)
    if s["actif"] and s["debut"] and s["faits"]:
        per = (time.time() - s["debut"]) / s["faits"]
        s["reste_s"] = round(per * (s["total"] - s["faits"]))
    return {"traitement": s, "compte": store.counts(), "dossier_exports": str(EXPORTS), "dossier_donnees": str(DATA)}


@app.get("/api/fiches")
def fiches():
    return store.list()


@app.post("/api/import")
async def import_files(files: list[UploadFile] = File(...)):
    added, skipped, rejected = 0, 0, []
    for f in files:
        name = Path(f.filename or "document.pdf").name
        if not name.lower().endswith(".pdf"):
            rejected.append(name)
            continue
        data = await f.read()
        if data[:5] != b"%PDF-":
            rejected.append(name + " (pas un PDF)")
            continue
        digest = hashlib.sha256(data).hexdigest()[:12]
        target = store.uploads / f"{digest}_{name}"
        if not target.exists():
            target.write_bytes(data)
        _id, new = store.add(target, "import")
        if new:
            # afficher le nom d'origine, sans le préfixe technique
            with store.lock:
                store.db.execute("UPDATE documents SET filename=? WHERE id=?", (name, _id))
                store.db.commit()
            added += 1
        else:
            skipped += 1
    return {"ajoutes": added, "deja_presents": skipped, "rejetes": rejected}


@app.post("/api/import-dossier")
def import_folder(req: FolderReq):
    p = Path(req.path).expanduser()
    if not p.is_dir():
        raise HTTPException(400, f"Dossier introuvable : {p}")
    it = p.rglob("*") if req.recursive else p.glob("*")
    added = skipped = 0
    for f in sorted(it):
        if f.is_file() and f.suffix.lower() == ".pdf" and not f.name.startswith("."):
            _id, new = store.add(f, "dossier")
            added += int(new)
            skipped += int(not new)
    return {"ajoutes": added, "deja_presents": skipped, "dossier": str(p)}


@app.post("/api/choisir-dossier")
def pick_folder():
    """Ouvre le sélecteur de dossier du système (macOS : Finder ; Windows / Linux : boîte de dialogue Tk)
    et renvoie le chemin choisi. Le serveur tourne sur l'ordinateur de l'utilisateur : la fenêtre s'ouvre chez lui."""
    if sys.platform == "darwin":
        cmd = ["osascript", "-e", 'POSIX path of (choose folder with prompt "Choisir le dossier contenant les fiches PEP")']
    else:
        cmd = [sys.executable, "-c",
               "import tkinter as tk; from tkinter import filedialog; r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True); "
               "print(filedialog.askdirectory(title='Choisir le dossier contenant les fiches PEP') or '')"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except Exception as e:
        raise HTTPException(500, f"Sélecteur de dossier indisponible : {e}")
    path = r.stdout.strip()
    if r.returncode != 0 and "tkinter" in (r.stderr or ""):
        raise HTTPException(501, "Sélecteur de dossier indisponible (module tkinter absent de Python) : "
                                 "glissez les PDF ou le dossier dans la fenêtre.")
    if r.returncode != 0 or not path:
        return {"path": ""}
    return {"path": path}


@app.post("/api/traiter")
def traiter(req: Ids):
    ids = req.ids if req.ids else store.pending_ids()
    if req.ids:
        store.reset(req.ids)
    if not ids:
        return {"lance": False, "raison": "Aucune fiche en attente"}
    ok = worker.start(ids, fast=req.mode == "rapide")
    return {"lance": ok, "raison": "" if ok else "Un traitement est déjà en cours", "nombre": len(ids)}


@app.post("/api/tout-retraiter")
def tout_retraiter(req: Ids):
    if worker.state["actif"]:
        return {"lance": False, "raison": "Un traitement est déjà en cours"}
    store.reset(None)
    ids = store.pending_ids()
    return {"lance": worker.start(ids, fast=req.mode == "rapide"), "nombre": len(ids)}


@app.post("/api/arreter")
def arreter():
    worker.state["arret_demande"] = True
    return {"ok": True}


@app.post("/api/supprimer")
def supprimer(req: Ids):
    if worker.state["actif"]:
        raise HTTPException(409, "Traitement en cours : arrêtez-le avant de retirer des fiches")
    store.delete(req.ids or [])
    return {"ok": True}


@app.get("/api/fiches/{doc_id}")
def fiche(doc_id: int):
    d = store.get(doc_id)
    if not d:
        raise HTTPException(404, "Fiche inconnue")
    res = store.load_result(doc_id)
    val = store.load_validations(doc_id)
    err = store.results / f"{doc_id}.error.txt"
    return {"document": d, "resultat": res, "validations": val, "trace_erreur": err.read_text("utf-8")[-2000:] if err.exists() and not res else "",
            "controle_gwp": review_rows(res, val, d), "validations_orphelines": orphan_validations(res, val)}


@app.get("/api/a-verifier")
def a_verifier(toutes: int = 0):
    """Valeurs GWP-total / GWP de toutes les fiches traitées : par défaut seulement celles qui attendent une décision."""
    lignes, orphelines = [], 0
    for d in store.list():
        res = store.load_result(d["id"])
        if not res:
            continue
        val = store.load_validations(d["id"])
        orphelines += len(orphan_validations(res, val))
        lignes += [r for r in review_rows(res, val, d) if toutes or r["a_verifier"]]
    return {"lignes": lignes, "validations_orphelines": orphelines}


class ValItem(BaseModel):
    cle: str
    etat: str = ""
    correction: str = ""


class ValReq(BaseModel):
    items: list[ValItem]


@app.post("/api/fiches/{doc_id}/valider")
def valider(doc_id: int, req: ValReq):
    """Enregistre le contrôle manuel de valeurs : « validée », « erronée » (avec la valeur correcte lue par l'utilisateur) ou retrait."""
    if not store.get(doc_id):
        raise HTTPException(404, "Fiche inconnue")
    return {"validations": store.set_validations(doc_id, [i.model_dump() for i in req.items])}


@app.get("/api/fiches/{doc_id}/pdf")
def fiche_pdf(doc_id: int):
    d = store.get(doc_id)
    if not d or not Path(d["path"]).exists():
        raise HTTPException(404, "PDF introuvable")
    return FileResponse(d["path"], media_type="application/pdf", filename=d["filename"], content_disposition_type="inline")


@app.get("/api/fiches/{doc_id}/page/{no}.png")
def fiche_page(doc_id: int, no: int, hl: str = "", dpi: int = 110):
    """Image d'une page, avec en surbrillance le cadre de la valeur demandée (preuve de provenance)."""
    d = store.get(doc_id)
    if not d or not Path(d["path"]).exists():
        raise HTTPException(404, "PDF introuvable")
    pdf = pymupdf.open(d["path"])
    if not 1 <= no <= len(pdf):
        raise HTTPException(404, "Page inconnue")
    page = pdf[no - 1]
    if page.rotation:
        page.remove_rotation()
    if hl:
        try:
            for part in hl.split(";"):
                x0, y0, x1, y1 = [float(x) for x in part.split(",")]
                r = pymupdf.Rect(x0 - 2, y0 - 2, x1 + 2, y1 + 2)
                page.draw_rect(r, color=(0.85, 0.1, 0.1), width=1.4, fill=(1, 0.9, 0.2), fill_opacity=0.35)
        except Exception:
            pass
    pix = page.get_pixmap(dpi=max(60, min(200, dpi)))
    return Response(pix.tobytes("png"), media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/exporter")
def exporter(req: Ids):
    docs = [d for d in store.list() if d["status"] in ("ok", "à vérifier", "erreur") and (not req.ids or d["id"] in req.ids)]

    def gen():
        for d in docs:
            res = store.load_result(d["id"])
            if res:
                res["fichier"] = d["filename"]
                res["chemin"] = d["path"]
                res["validations"] = store.load_validations(d["id"])
                yield res

    if not docs:
        raise HTTPException(400, "Aucune fiche traitée à exporter")
    info = export_all(gen(), EXPORTS)
    return info


@app.get("/api/exports")
def exports_list():
    out = []
    for d in sorted(EXPORTS.glob("export_*"), reverse=True):
        f = d / "export.json"
        if f.exists():
            try:
                out.append(json.loads(f.read_text("utf-8")))
            except Exception:
                pass
    return out


@app.get("/api/exports/fichier")
def export_file(path: str):
    p = Path(path).resolve()
    if EXPORTS.resolve() not in p.parents or not p.is_file():
        raise HTTPException(404, "Fichier d'export inconnu")
    return FileResponse(p, filename=p.name)


@app.post("/api/ouvrir")
def ouvrir(req: FolderReq):
    """Ouvre dans le Finder un dossier d'export (ou le dossier des exports)."""
    p = Path(req.path).resolve()
    allowed = [EXPORTS.resolve(), DATA.resolve()]
    if not any(a == p or a in p.parents for a in allowed) or not p.exists():
        raise HTTPException(400, "Chemin non autorisé")
    if sys.platform == "win32":
        os.startfile(str(p))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(p)])
    return {"ok": True}


@app.exception_handler(Exception)
async def on_error(_request, exc):
    return JSONResponse({"detail": f"Erreur interne : {exc}"}, status_code=500)


def main():
    import uvicorn

    port = int(os.environ.get("PEP_PORT", "8756"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
