"""Sorteo de la revisión al azar del lote 2 (plan v06, Anexo E; decisión D5).

Por tanda, sortea el 20 % de los paquetes etiquetados por UN solo experto (semilla 42). Cada paquete sorteado lo
etiqueta además el OTRO experto, de forma independiente y a ciegas (sin la etiqueta previa ni la alerta del
preetiquetado). El resultado se informa como acuerdo entre expertos.
Uso (raíz del repositorio):  python tools/sortear_revision_l2.py L2a
Escribe data/interim/PRIVADO_revision_azar_<TANDA>.csv y no sobrescribe si ya existe."""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

tanda = sys.argv[1] if len(sys.argv) > 1 else "L2a"
raiz = Path.cwd()
sel_p = raiz / "data" / "interim" / f"PRIVADO_prueba_{tanda}_seleccion.csv"
out = raiz / "data" / "interim" / f"PRIVADO_revision_azar_{tanda}.csv"
if out.exists():
    sys.exit(f"Ya existe {out.name}: el sorteo de {tanda} ya se hizo y no se repite.")
sel = pd.read_csv(sel_p, dtype=str)
uno = sel[sel["asignado"].isin(["A", "B"])].sort_values("paquete_id").reset_index(drop=True)
k = math.ceil(0.20 * len(uno))
idx = np.random.default_rng(42).choice(len(uno), size=k, replace=False)
s = uno.iloc[sorted(idx)][["paquete_id", "asignado"]].copy()
s["segundo_experto"] = s["asignado"].map({"A": "B", "B": "A"})
s["tanda"] = tanda
s.to_csv(out, index=False)
print(f"Tanda {tanda}: {len(uno)} paquetes de un solo experto; sorteados {k} (20 %, semilla 42) -> {out.name}")
for x in ("A", "B"):
    print(f"  Experto {x} etiqueta además, a ciegas:", ", ".join(s.loc[s["segundo_experto"] == x, "paquete_id"]) or "—")
