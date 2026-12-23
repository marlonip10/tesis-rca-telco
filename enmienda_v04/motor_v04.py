"""Motor v0.4 · análisis SECUNDARIO preespecificado (enmienda del 24-dic-2026). Se evalúa SOLO en el lote 2.

Diseñado con el análisis de errores del lote 1 (9 fallos de T3+ en 18 confirmados). Hereda el motor congelado
(src/motor.py, sin modificarlo) y agrega cuatro componentes, cada uno con su interruptor para la ablación:

  C1 · gestion_ampliada : completa la lista de eventos de gestión con «The Device is offline» y «COMMUN_FAIL», que
                          el gestor registra como pérdida de comunicación pero no estaban en TIPOS_PERDIDA_GESTION.
  C2 · protocolo        : los cambios de estado de protocolo (IPv6, IS-IS, BGP) se tratan como consecuencia de la
                          alarma física de enlace, con el mismo factor 0,1. Si un episodio solo tiene cambios de
                          protocolo, el factor los afecta a todos por igual y no cambia su orden.
  C3 · intervalo_real   : la tolerancia de cada pérdida de conectividad es el intervalo real desde la captura válida
                          anterior (mínimo 900 s), en vez de 900 s fijos (compromiso del plan v05, sección 4.7).
  C4 · regla_a          : dentro del equipo propuesto en primer lugar, se pone primero su alarma más temprana que no
                          sea de gestión ni de protocolo (regla a de la guía: primer segundo en el equipo de inicio).

Ningún componente usa etiquetas ni salidas de la prueba en tiempo de ejecución.
"""
import time
import numpy as np
import pandas as pd

from src.motor import HawkesTopologico, TIPOS_PERDIDA_GESTION

GESTION_EXTRA = ("The Device is offline", "COMMUN_FAIL")
PROTOCOLO = ("Interface IPv6 status changed", "IPv6 Status on All Interfaces Bound to a VPN Instance Being Down",
             "IS-IS Adjacency Changed", "BGP Status Changed", "Bgp Peer Backward Transition")
COMPONENTES = ("gestion_ampliada", "protocolo", "intervalo_real", "regla_a")


def tipos_consecuencia_v04(gestion_ampliada=True, protocolo=True):
    t = tuple(TIPOS_PERDIDA_GESTION)
    if gestion_ampliada:
        t += GESTION_EXTRA
    if protocolo:
        t += PROTOCOLO
    return t


def tolerancia_real(df_inc, capturas, minimo=900.0):
    """C3: para cada pérdida de conectividad (tolerancia_s > 0), tolerancia = instante de su captura − instante de la
    captura completa anterior, con un mínimo de 900 s. Necesita la columna ventana_id_original (captura donde se vio)."""
    d = df_inc.copy()
    if "tolerancia_s" not in d or "ventana_id_original" not in d:
        return d
    ts = capturas.drop_duplicates("ventana_id").set_index("ventana_id")["ventana_ts"]
    completas = np.sort(pd.to_datetime(capturas.loc[capturas["completa"], "ventana_ts"]).dropna().to_numpy())
    w = pd.to_numeric(d["tolerancia_s"], errors="coerce").fillna(0.0)
    es_perdida = w > 0
    t_cap = pd.to_datetime(d.loc[es_perdida, "ventana_id_original"].map(ts))
    idx = np.searchsorted(completas, t_cap.to_numpy(), side="left") - 1
    previa = pd.Series([completas[i] if i >= 0 else pd.NaT for i in idx], index=t_cap.index)
    gap = (t_cap - pd.to_datetime(previa)).dt.total_seconds()
    d.loc[es_perdida, "tolerancia_s"] = np.maximum(minimo, gap.fillna(minimo).to_numpy())
    return d


class HawkesV04(HawkesTopologico):
    """Motor congelado + componentes C1 a C4. Los parámetros temporales y topológicos son los congelados."""

    def __init__(self, G, J=None, gestion_ampliada=True, protocolo=True, intervalo_real=True, regla_a=True,
                 capturas=None, penalizacion=0.1, **hp):
        super().__init__(G, J=J, tipos_consecuencia=tipos_consecuencia_v04(gestion_ampliada, protocolo),
                         penalizacion=penalizacion, **hp)
        self.intervalo_real, self.regla_a, self.capturas = intervalo_real, regla_a, capturas
        self.componentes = {"gestion_ampliada": gestion_ampliada, "protocolo": protocolo,
                            "intervalo_real": intervalo_real, "regla_a": regla_a}

    def _prep(self, df_inc):
        if self.intervalo_real and self.capturas is not None:
            return tolerancia_real(df_inc, self.capturas)
        return df_inc

    def fit(self, df_inc):
        return super().fit(self._prep(df_inc))

    def rankear(self, df_inc, nivel="alarma"):
        df_inc = self._prep(df_inc)
        cons = set(self.tipos_consecuencia or ())
        salida = []
        for ev in self._eventos(df_inc):
            t0 = time.perf_counter()
            p0, desc, sc, _ = self._scores(ev)
            d = pd.DataFrame({"equipo": ev["equipo"], "alarma": ev["tipo"], "score": sc, "p_fondo": p0,
                              "explica": desc, "t": ev["t"]})
            d = d.sort_values(["score", "t"], ascending=[False, True]).drop_duplicates(
                "equipo" if nivel == "equipo" else ["equipo", "alarma"]).reset_index(drop=True)
            if self.regla_a and nivel == "alarma" and len(d):
                top = d.at[0, "equipo"]
                del_top = d[d["equipo"] == top].assign(_c=lambda x: x["alarma"].isin(cons))
                del_top = del_top.sort_values(["_c", "t", "score"], ascending=[True, True, False]).drop(columns="_c")
                d = pd.concat([del_top, d[d["equipo"] != top]], ignore_index=True)
            d["rank"] = np.arange(1, len(d) + 1)
            d["incidente_id"] = ev["incidente_id"]
            d["metodo"] = "hawkes_v04"
            d["seg"] = time.perf_counter() - t0
            salida.append(d.drop(columns="t"))
        cols = ["incidente_id", "equipo", "alarma", "rank", "score", "p_fondo", "explica", "metodo", "seg"]
        return pd.concat(salida, ignore_index=True)[cols] if salida else pd.DataFrame(columns=cols)
