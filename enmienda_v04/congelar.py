"""Congelamiento de la enmienda v0.4 (24-dic-2026): escribe config/enmienda_v04.json con la fecha, la huella del
código de la enmienda (enmienda_v04/*.py), la comprobación de que src/ sigue igual que el 16-dic y las reglas
registradas. No sobrescribe un archivo existente."""
import glob, hashlib, json, os
from datetime import datetime

ARCHIVO = os.path.join("config", "enmienda_v04.json")


def huella_enmienda(raiz):
    h = hashlib.sha1()
    for p in sorted(glob.glob(os.path.join(raiz, "enmienda_v04", "*.py"))):
        with open(p, "rb") as f:
            h.update(f.read().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def congelar_enmienda(raiz, contenido):
    from src.episodios import estado_protocolo
    ruta = os.path.join(raiz, ARCHIVO)
    if os.path.exists(ruta):
        raise FileExistsError(f"La enmienda ya está congelada ({ruta}). No se sobrescribe.")
    est = estado_protocolo(raiz)
    if not est.get("codigo_sin_cambios"):
        raise RuntimeError("src/ cambió desde el congelamiento del 16-dic: no se congela la enmienda.")
    reg = {"congelado": datetime.now().isoformat(timespec="seconds"), "huella_enmienda": huella_enmienda(raiz),
           "huella_codigo_congelado": est.get("huella_codigo"), **contenido}
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    return reg


def estado_enmienda(raiz):
    ruta = os.path.join(raiz, ARCHIVO)
    if not os.path.exists(ruta):
        return {"congelada": False}
    with open(ruta, encoding="utf-8") as f:
        reg = json.load(f)
    reg["congelada"] = True
    reg["enmienda_sin_cambios"] = reg.get("huella_enmienda") == huella_enmienda(raiz)
    return reg
