# -*- coding: utf-8 -*-
"""
Conectividad de los equipos (v0.3): estado de gestión de cada equipo en cada captura y eventos de pérdida/recuperación.

Fuente: el campo «Communication Status» de los JSON de estado de cada captura (Tx_Pasco.json y
routers_ATN910_pasco.json por «NE IP Address»; RTN_pasco.json por «address»). Valores vistos: Normal / Interrupted.
Interrupted = sin conectividad (confirmado con el NOC).

Reglas (acordadas):
  - No se cuenta el ESTADO sino el CAMBIO: «pérdida de conectividad» cuando un equipo pasa de Normal a Interrupted entre
    dos capturas en las que se observó, y «recuperación» en el paso contrario. La hora del evento es la de la captura
    (la pérdida ocurrió en los 15 min anteriores: tolerancia de 900 s en el motor).
  - Un equipo que ya está Interrupted la primera vez que se observa, o que sigue así 24 h o más, es una
    DESCONEXIÓN CRÓNICA: queda registrada, pero su estado no genera eventos nuevos.
  - Un cambio que se observa en la primera captura después de más de 1 hora sin capturas (noche, domingo, corte)
    queda marcado «tras hueco».
  - Los radios sectoriales (RTN510_AP) no son candidatos: su pérdida solo cuenta como señal de que su sitio está afectado.

Uso:
    from src.conectividad import cargar_conectividad, eventos_conectividad
    tabla = cargar_conectividad("data/raw", "data/processed")
    ev = eventos_conectividad(tabla, desfase_h=-5)
"""
import os
import json

import numpy as np
import pandas as pd

try:
    from .ingesta import (leer_json, cargar_inventario, listar_capturas, parse_ventana_ts, huella_capturas,
                          filtrar_reserva, ESTADO_COL)
except ImportError:
    from ingesta import (leer_json, cargar_inventario, listar_capturas, parse_ventana_ts, huella_capturas,
                         filtrar_reserva, ESTADO_COL)

ESTADOS_CONECTADO = {"Normal"}
ESTADOS_SIN_CONEXION = {"Interrupted"}
GESTORES = [("Tx_Pasco.json", "NE IP Address", "Transporte"),
            ("routers_ATN910_pasco.json", "NE IP Address", "Acceso · Router"),
            ("RTN_pasco.json", "address", "Acceso · Radio")]
HUECO_MIN = 65            # más de 1 hora (4 capturas) sin capturas = hueco
CRONICA_H = 24.0          # una desconexión de 24 h o más es crónica
TOLERANCIA_S = 900.0      # la pérdida ocurrió en los 15 min previos a la captura
EVENTO_PERDIDA = "CONECTIVIDAD_PERDIDA"
EVENTO_RECUPERACION = "CONECTIVIDAD_RECUPERADA"


def _conectado(v):
    v = str(v).strip()
    return True if v in ESTADOS_CONECTADO else False if v in ESTADOS_SIN_CONEXION else np.nan


def tabla_conectividad(base_dir, red_inv=None, capturas=None):
    """Una fila por (captura, equipo de un gestor): estado crudo, conectado (True/False/NaN) y datos de inventario."""
    if red_inv is None:
        red_inv = cargar_inventario(os.path.join(base_dir, "red.xlsx"), verbose=False)
    capturas = capturas or listar_capturas(base_dir)[0]
    partes = []
    for c in capturas:
        for archivo, clave, gestor in GESTORES:
            e = leer_json(os.path.join(base_dir, c, archivo))
            if e.empty or clave not in e.columns or ESTADO_COL not in e.columns:
                continue
            partes.append(pd.DataFrame({"ventana_id": c, "gestor": gestor,
                                        "address": e[clave].astype(str).str.strip(),
                                        "estado": e[ESTADO_COL].astype(str).str.strip()}))
    cols = ["ventana_id", "ventana_ts", "gestor", "address", "estado", "conectado"]
    if not partes:
        return pd.DataFrame(columns=cols)
    t = pd.concat(partes, ignore_index=True).drop_duplicates(["ventana_id", "address"])
    t["ventana_ts"] = t["ventana_id"].map(parse_ventana_ts)
    t["conectado"] = t["estado"].map(_conectado)
    inv = red_inv[["IP_Equipo", "NOMBRE DE EQUIPO EN RED", "CODIGO DE NODO", "Red", "TIPO", "rol_equipo"]]
    t = t.merge(inv, left_on="address", right_on="IP_Equipo", how="left").drop(columns="IP_Equipo")
    t["en_inventario"] = t["NOMBRE DE EQUIPO EN RED"].notna()
    t["sectorial"] = t["rol_equipo"].eq("sectorial")
    return t.sort_values(["ventana_ts", "gestor", "address"]).reset_index(drop=True)


def cargar_conectividad(base_dir, proc_dir, forzar=False, incluir_reserva=False, raiz=None):
    """Como tabla_conectividad, con caché en data/processed (se rehace si cambian las capturas o red.xlsx).
    Respeta el bloqueo de la reserva de prueba."""
    os.makedirs(proc_dir, exist_ok=True)
    pq = os.path.join(proc_dir, "conectividad.parquet")
    meta = os.path.join(proc_dir, "conectividad.huella.json")
    h = huella_capturas(base_dir)
    t = None
    if not forzar and os.path.exists(pq) and os.path.exists(meta):
        with open(meta, encoding="utf-8") as f:
            if json.load(f).get("huella") == h:
                t = pd.read_parquet(pq)
    if t is None:
        t = tabla_conectividad(base_dir)
        t.to_parquet(pq, index=False)
        with open(meta, "w", encoding="utf-8") as f:
            json.dump({"huella": h, "filas": int(len(t))}, f)
    return filtrar_reserva(t, incluir_reserva=incluir_reserva, raiz=raiz, verbose=False)


def tramos_capturas(ventanas, hueco_min=HUECO_MIN):
    """Capturas ordenadas con su tramo continuo: un hueco de más de `hueco_min` minutos abre un tramo nuevo.
    `ventanas`: DataFrame con ventana_id y ventana_ts. Devuelve ventana_id, ventana_ts, idx, tramo, tras_hueco."""
    v = (ventanas[["ventana_id", "ventana_ts"]].drop_duplicates("ventana_id").sort_values("ventana_ts")
         .reset_index(drop=True))
    gap = v["ventana_ts"].diff().dt.total_seconds().div(60)
    v["tras_hueco"] = gap.isna() | (gap > hueco_min)
    v["tramo"] = v["tras_hueco"].cumsum()
    v["idx"] = np.arange(len(v))
    return v


def eventos_conectividad(tabla, desfase_h=0, hueco_min=HUECO_MIN, cronica_h=CRONICA_H, solo_inventario=True):
    """Eventos de pérdida y recuperación de conectividad por equipo (solo cambios entre capturas observadas).

    Devuelve un DataFrame con: ventana_id, ventana_ts, t_evento (UTC sin zona = ventana_ts − desfase_h), address,
    equipo, sitio, Red, rol_equipo, sectorial, tipo (perdida | recuperacion), tras_hueco, duracion_h (de la
    desconexión que empieza), cronica (la desconexión dura ≥ cronica_h) y en_curso (sigue al final de los datos).
    Las desconexiones crónicas sin inicio observado quedan en .attrs['sin_inicio'] (conteo por equipo)."""
    cols = ["ventana_id", "ventana_ts", "t_evento", "gestor", "address", "equipo", "sitio", "Red", "rol_equipo",
            "sectorial", "tipo", "tras_hueco", "duracion_h", "cronica", "en_curso"]
    t = tabla[tabla["conectado"].notna()].copy()
    if solo_inventario:
        t = t[t["en_inventario"]]
    if t.empty:
        return pd.DataFrame(columns=cols)
    tr = tramos_capturas(tabla)
    t = t.merge(tr[["ventana_id", "tras_hueco"]], on="ventana_id", how="left")
    t = t.sort_values(["address", "ventana_ts"])
    t["conectado"] = t["conectado"].astype(bool)
    prev = t.groupby("address")["conectado"].shift(1)
    t["cambio"] = prev.notna() & (prev.astype("boolean") != t["conectado"])
    # rachas de desconexión: para la duración y la marca de crónica
    t["racha"] = (t["conectado"] != t.groupby("address")["conectado"].shift(1)).cumsum()
    rach = (t[~t["conectado"]].groupby("racha")
            .agg(ini=("ventana_ts", "min"), fin=("ventana_ts", "max"), address=("address", "first")))
    sig = t[t["conectado"]].groupby("address")["ventana_ts"].apply(list)
    dur = {}
    for r, x in rach.iterrows():
        nxt = [s for s in sig.get(x["address"], []) if s > x["fin"]]
        fin = nxt[0] if nxt else x["fin"]
        dur[r] = ((fin - x["ini"]).total_seconds() / 3600, not nxt)
    ev = t[t["cambio"]].copy()
    ev["tipo"] = np.where(ev["conectado"], "recuperacion", "perdida")
    ev["duracion_h"] = [dur.get(r, (np.nan, False))[0] if not c else np.nan for r, c in zip(ev["racha"], ev["conectado"])]
    ev["en_curso"] = [dur.get(r, (np.nan, False))[1] if not c else False for r, c in zip(ev["racha"], ev["conectado"])]
    ev["cronica"] = ev["duracion_h"].ge(cronica_h)
    ev["t_evento"] = pd.to_datetime(ev["ventana_ts"]) - pd.Timedelta(hours=desfase_h)
    ev = ev.rename(columns={"NOMBRE DE EQUIPO EN RED": "equipo", "CODIGO DE NODO": "sitio"})
    primeras = t.groupby("address").head(1)
    sin_inicio = primeras[~primeras["conectado"]]
    out = ev[cols].sort_values(["ventana_ts", "address"]).reset_index(drop=True)
    out.attrs["sin_inicio"] = int(sin_inicio["address"].nunique())
    out.attrs["sin_inicio_sectoriales"] = int(sin_inicio["sectorial"].sum())
    return out


def resumen_conectividad(tabla, ev, umbral_masiva=3):
    """Conteos agregados (sin nombres) para validar la conectividad antes de usarla."""
    t = tabla[tabla["en_inventario"]]
    filas = []
    for gestor, g in t.groupby("gestor"):
        e = ev[ev["address"].isin(set(g["address"]))]
        per = e[e["tipo"] == "perdida"]
        filas.append({"gestor": gestor, "equipos": g["address"].nunique(),
                      "sectoriales": g.loc[g["sectorial"], "address"].nunique(),
                      "%_equipo_captura_interrumpido": round(100 * float((g["conectado"] == False).mean()), 1),  # noqa: E712
                      "perdidas": len(per), "perdidas_sin_sectoriales": int((~per["sectorial"]).sum()),
                      "perdidas_cronicas_(>=24h)": int(per["cronica"].sum()),
                      "perdidas_tras_hueco": int(per["tras_hueco"].sum()),
                      "recuperaciones": int((e["tipo"] == "recuperacion").sum())})
    res = pd.DataFrame(filas)
    por_cap = (ev[(ev["tipo"] == "perdida") & ~ev["sectorial"]].groupby("ventana_id").size())
    res.attrs["capturas_con_caida_masiva"] = int((por_cap >= umbral_masiva).sum())
    res.attrs["max_perdidas_en_una_captura"] = int(por_cap.max()) if len(por_cap) else 0
    res.attrs["equipos_desconectados_sin_inicio_observado"] = ev.attrs.get("sin_inicio", 0)
    return res


def eventos_a_filas(ev, solo_perdidas=False):
    """Pasa los eventos de conectividad al formato de las alarmas (para la línea de tiempo, los episodios y el motor).
    alarmName = CONECTIVIDAD_PERDIDA / CONECTIVIDAD_RECUPERADA; severity 1 (pérdida) / 4 (recuperación)."""
    e = ev[ev["tipo"] == "perdida"] if solo_perdidas else ev
    if e.empty:
        return pd.DataFrame()
    out = pd.DataFrame({
        "ventana_id": e["ventana_id"].values, "ventana_ts": e["ventana_ts"].values,
        "CODIGO DE NODO": e["sitio"].values, "NOMBRE DE EQUIPO EN RED": e["equipo"].values,
        "Red": e["Red"].values, "rol_equipo": e["rol_equipo"].values, "address": e["address"].values,
        "segmento_red": e["gestor"].values if "gestor" in e else None,
        "alarmName": np.where(e["tipo"] == "perdida", EVENTO_PERDIDA, EVENTO_RECUPERACION),
        "severity": np.where(e["tipo"] == "perdida", 1, 4),
        "severidad_txt": np.where(e["tipo"] == "perdida", "Crítica", "Advertencia"),
        "probableCause": "Communication Status: " + np.where(e["tipo"] == "perdida", "Normal→Interrupted",
                                                              "Interrupted→Normal"),
        "moi": "conectividad", "t_evento": pd.to_datetime(e["t_evento"]).values, "fuente_t_evento": "captura",
        "tolerancia_s": TOLERANCIA_S, "tipo_evento": "conectividad",
        "sectorial": e["sectorial"].values, "cronica_conectividad": e["cronica"].values,
        "tras_hueco_evento": e["tras_hueco"].values})
    return out
