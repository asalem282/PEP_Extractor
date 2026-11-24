"""Stockage local : base SQLite des fiches et résultats JSON (un fichier par fiche)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  filename TEXT NOT NULL, path TEXT NOT NULL UNIQUE, source TEXT, sha256 TEXT,
  status TEXT NOT NULL DEFAULT 'en attente', message TEXT DEFAULT '',
  added_at REAL, processed_at REAL, duration REAL,
  pep_id TEXT DEFAULT '', fabricant TEXT DEFAULT '', produit TEXT DEFAULT '', n_pages INTEGER,
  stats TEXT DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_status ON documents(status);
"""


def value_key(v: dict) -> str:
    """Clé stable d'une valeur : page + position dans la page + texte lu. Une validation ne s'applique donc
    plus si, après un nouveau traitement, la valeur lue à cet endroit a changé."""
    b = v.get("bbox")
    pos = f"{int(b[0])},{int(b[1])}" if b else f"{v.get('table_id')}/{v.get('ligne')}/{v.get('colonne')}"
    return f"{v.get('page')}|{pos}|{v.get('valeur_texte', '')}"


GWP_CODES = ("GWP-total", "GWP")
# provenance recopiée dans chaque décision humaine (validation ou correction)
SOURCE_FIELDS = ("page", "bbox", "table_id", "ligne", "colonne", "indicateur_original", "indicateur_code", "unite",
                 "phase_originale", "module", "module_deduit", "perimetre", "source", "lecteur", "fiabilite")


def gwp_summary(res: dict, validations: dict | None = None) -> dict:
    """Bilan limité au seul indicateur suivi : le changement climatique total (GWP-total)."""
    V = validations or {}
    vals = [v for v in res.get("indicateurs", []) if v.get("indicateur_code") in GWP_CODES]
    st = [V.get(value_key(v), {}).get("etat") for v in vals]
    n_ver = sum(1 for v, e in zip(vals, st) if v["fiabilite"] != "élevée" and e != "validée")
    out = {"n": len(vals), "lignes": len({(v["table_id"], v["ligne"]) for v in vals}),
           "a_verifier": sum(1 for v in vals if v["fiabilite"] == "à vérifier"),
           "manquantes": sum(1 for v in vals if v["fiabilite"] == "manquante"),
           "validees": st.count("validée"), "erronees": st.count("erronée"), "reste_a_controler": n_ver}
    out["statut"] = "à vérifier" if not vals or n_ver or out["erronees"] else "ok"
    return out


class Store:
    def __init__(self, data_dir: str | Path):
        self.dir = Path(data_dir)
        self.results = self.dir / "resultats"
        self.uploads = self.dir / "pdf_importes"
        self.cache = self.dir / "cache"
        self.validations = self.dir / "validations"
        for d in (self.dir, self.results, self.uploads, self.cache, self.validations):
            d.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.dir / "pep.sqlite", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.lock:
            self.db.executescript(SCHEMA)
            have = {r["name"] for r in self.db.execute("PRAGMA table_info(documents)")}
            for col in ("n_valides", "n_errones"):
                if col not in have:
                    self.db.execute(f"ALTER TABLE documents ADD COLUMN {col} INTEGER DEFAULT 0")
            # un traitement interrompu par la fermeture de l'application redevient « en attente »
            self.db.execute("UPDATE documents SET status='en attente', message='' WHERE status='en cours'")
            self.db.commit()

    # ------------------------------------------------------------------ documents
    def add(self, path: str | Path, source: str) -> tuple[int, bool]:
        path = str(Path(path).resolve())
        with self.lock:
            row = self.db.execute("SELECT id FROM documents WHERE path=?", (path,)).fetchone()
            if row:
                return row["id"], False
            cur = self.db.execute("INSERT INTO documents(filename, path, source, added_at) VALUES(?,?,?,?)",
                                  (Path(path).name, path, source, time.time()))
            self.db.commit()
            return cur.lastrowid, True

    def list(self) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT * FROM documents ORDER BY id").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["stats"] = json.loads(d["stats"] or "{}")
            out.append(d)
        return out

    def get(self, doc_id: int) -> dict | None:
        with self.lock:
            r = self.db.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["stats"] = json.loads(d["stats"] or "{}")
        return d

    def set_status(self, doc_id: int, status: str, message: str = ""):
        with self.lock:
            self.db.execute("UPDATE documents SET status=?, message=? WHERE id=?", (status, message, doc_id))
            self.db.commit()

    def pending_ids(self) -> list[int]:
        with self.lock:
            return [r["id"] for r in self.db.execute("SELECT id FROM documents WHERE status='en attente' ORDER BY id")]

    def reset(self, ids: list[int] | None = None):
        with self.lock:
            if ids is None:
                self.db.execute("UPDATE documents SET status='en attente', message=''")
            else:
                self.db.executemany("UPDATE documents SET status='en attente', message='' WHERE id=?", [(i,) for i in ids])
            self.db.commit()

    def delete(self, ids: list[int]):
        with self.lock:
            for i in ids:
                d = self.get(i)
                if not d:
                    continue
                (self.results / f"{i}.json").unlink(missing_ok=True)
                (self.validations / f"{i}.json").unlink(missing_ok=True)
                p = Path(d["path"])
                if d["source"] == "import" and self.uploads in p.parents:
                    p.unlink(missing_ok=True)  # seule la copie importée est supprimée, jamais un fichier d'origine
                self.db.execute("DELETE FROM documents WHERE id=?", (i,))
            self.db.commit()

    # ------------------------------------------------------------------ résultats
    def save_result(self, doc_id: int, res: dict):
        ident = {f["champ"]: f["valeur"] for f in res.get("identite", [])}
        msg = ""
        errs = [w["message"] for w in res.get("avertissements", []) if w["niveau"] == "erreur"]
        if errs:
            msg = errs[0][:300]
        # le statut de la fiche ne dépend que du GWP-total (seul indicateur suivi)
        g = gwp_summary(res, self.load_validations(doc_id))
        res.setdefault("stats", {})["gwp"] = g
        status = res["statut"] if res["statut"] == "erreur" else g["statut"]
        if status != "erreur" and not g["n"]:
            msg = "aucun GWP-total trouvé dans cette fiche"
        (self.results / f"{doc_id}.json").write_text(json.dumps(res, ensure_ascii=False), "utf-8")
        with self.lock:
            self.db.execute(
                "UPDATE documents SET status=?, message=?, processed_at=?, duration=?, sha256=?, pep_id=?, fabricant=?, "
                "produit=?, n_pages=?, stats=? WHERE id=?",
                (status, msg, time.time(), res.get("stats", {}).get("duree_s"), res.get("sha256", ""),
                 ident.get("identifiant_pep", ""), ident.get("fabricant", ""), ident.get("nom_produit", ""),
                 res.get("n_pages"), json.dumps(res.get("stats", {}), ensure_ascii=False), doc_id))
            self.db.commit()
        self.refresh_validation_counts(doc_id)

    def load_result(self, doc_id: int) -> dict | None:
        f = self.results / f"{doc_id}.json"
        if not f.exists():
            return None
        return json.loads(f.read_text("utf-8"))

    # ------------------------------------------------------------------ validations manuelles
    def load_validations(self, doc_id: int) -> dict:
        f = self.validations / f"{doc_id}.json"
        if not f.exists():
            return {}
        try:
            return json.loads(f.read_text("utf-8"))
        except Exception:
            return {}

    def set_validations(self, doc_id: int, items: list[dict]) -> dict:
        """items : [{cle, etat ('validée' | 'erronée' | ''), correction}] ; etat vide = retirer la validation."""
        with self.lock:
            cur = self.load_validations(doc_id)
            res = self.load_result(doc_id) or {}
            by_key = {value_key(v): v for v in res.get("indicateurs", []) + res.get("coefficients", [])}
            for it in items:
                key, etat = it.get("cle", ""), it.get("etat", "")
                if not key:
                    continue
                if etat in ("validée", "erronée"):
                    rec = {"etat": etat, "correction": (it.get("correction") or "").strip()[:80] if etat == "erronée" else "",
                           "date": time.strftime("%Y-%m-%d %H:%M")}
                    v = by_key.get(key)
                    if v:  # copie de la valeur extraite et de sa provenance au moment de la décision
                        rec["valeur_extraite"] = v.get("valeur_texte", "")
                        rec["source"] = {k: v.get(k) for k in SOURCE_FIELDS}
                        rec["source"]["sha256"] = res.get("sha256", "")
                        rec["source"]["fichier"] = res.get("fichier", "")
                    cur[key] = rec
                else:
                    cur.pop(key, None)
            tmp = self.validations / f"{doc_id}.json.tmp"
            tmp.write_text(json.dumps(cur, ensure_ascii=False), "utf-8")
            tmp.replace(self.validations / f"{doc_id}.json")
            self.refresh_validation_counts(doc_id, cur)
            return cur

    def refresh_validation_counts(self, doc_id: int, cur: dict | None = None):
        """Ne compte que les validations qui correspondent encore à une valeur du résultat courant."""
        cur = self.load_validations(doc_id) if cur is None else cur
        res = self.load_result(doc_id)
        if not res:
            return
        g = gwp_summary(res, cur)
        with self.lock:
            row = self.db.execute("SELECT status, stats FROM documents WHERE id=?", (doc_id,)).fetchone()
            stats = json.loads(row["stats"] or "{}")
            stats["gwp"] = g
            status = row["status"] if row["status"] in ("erreur", "en attente", "en cours") else g["statut"]
            self.db.execute("UPDATE documents SET n_valides=?, n_errones=?, status=?, stats=? WHERE id=?",
                            (g["validees"], g["erronees"], status, json.dumps(stats, ensure_ascii=False), doc_id))
            self.db.commit()

    def counts(self) -> dict:
        with self.lock:
            rows = self.db.execute("SELECT status, COUNT(*) n FROM documents GROUP BY status").fetchall()
        c = {r["status"]: r["n"] for r in rows}
        c["total"] = sum(c.values())
        return c
