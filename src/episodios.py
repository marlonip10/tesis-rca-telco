# -*- coding: utf-8 -*-
"""
Episodios por GRUPO DE DEPENDENCIA (v0.3): la unidad que se etiqueta y se evalúa. Reemplaza al «incidente» de la
v0.2c (alarmas de una misma ventana a ≤ 4 saltos), que se conserva en src/etiquetado.py para reproducir esos números.

Cómo trabaja el NOC y cómo lo reproduce el código:
  1. Sitios afectados de cada captura: sitios con alarmas NUEVAS o con equipos que PERDIERON conectividad
     (src/conectividad.py). Las alarmas que ya estaban activas en la captura anterior no cuentan como novedad.
  2. Grupo de dependencia: desde cada sitio afectado se sube por el árbol de dependencia (src/grafo.py ·
     arbol_dependencia, derivado de la topología de red.xlsx) mientras el padre también esté afectado. El sitio más
     alto alcanzado es la CABECERA. Los sitios sin equipos gestionados se saltan sin cortar la cadena. En un anillo,
     los sitios afectados vecinos dentro del mismo anillo (p. ej. los dos extremos de un corte) se juntan. El NOC no
     es cabecera de otros sitios: sus alarmas propias forman su propio grupo.
  3. Encadenamiento: el grupo de una captura se une a un episodio abierto si están relacionados (misma cabecera, una
     aguas arriba de la otra o sitios en común) y entre ambos hay como máximo `encadenar` capturas (4 = 1 hora). No se
     encadena a través de un hueco de más de 1 hora: el primer episodio después de un hueco queda «tras hueco».
  4. Alarmas persistentes de la cabecera: las alarmas de los equipos de la cabecera que ya estaban activas en la
     primera captura del episodio entran como candidatas si empezaron como máximo `persist_h` horas antes de la primera
     novedad del grupo. Las más antiguas se registran como «crónicas» (con su fecha) y no son candidatas.
  5. Un episodio necesita al menos `min_eventos` novedades (alarmas nuevas + pérdidas de conectividad).
  6. Corte de diagnóstico = primera captura en la que se observa el episodio (columna ventana_id del episodio).

Reserva de prueba (opción B): las capturas desde src.ingesta.CORTE_RESERVA quedan fuera hasta congelar el protocolo.

Uso:
    from src.episodios import construir_episodios
    df_epi, episodios = construir_episodios(df, G, ev_conect=ev, capturas=comp)
"""
import os
import glob
import json
import hashlib
from datetime import datetime

import numpy as np
import pandas as pd

try:
    from .grafo import arbol_dependencia, ancestros, dependientes, ubicar_alarmas
    from .etiquetado import asignar_tiempo_evento, detectar_desfase_horas, COL_EQUIPO, COL_SITIO
    from .ingesta import filtrar_reserva, periodo_de, CORTE_RESERVA, ARCHIVO_CONGELADO, RAIZ_REPO
    from .conectividad import tramos_capturas, eventos_a_filas
except ImportError:
    from grafo import arbol_dependencia, ancestros, dependientes, ubicar_alarmas
    from etiquetado import asignar_tiempo_evento, detectar_desfase_horas, COL_EQUIPO, COL_SITIO
    from ingesta import filtrar_reserva, periodo_de, CORTE_RESERVA, ARCHIVO_CONGELADO, RAIZ_REPO
    from conectividad import tramos_capturas, eventos_a_filas

ORIGENES_CANDIDATOS = ("nueva", "conectividad", "persistente")
CLAVE_ALARMA = (COL_EQUIPO, "alarmName", "moi")
SEGMENTO_ARCHIVO = {"Transporte": "alarmas_tx_pasco.json", "Acceso · Router": "alarmas_ax_pasco.json",
                    "Acceso · Radio": "alarmas_RTN_pasco.json"}


# ============================================================================================ alarmas nuevas
def marcar_nuevas_por_gestor(df, completitud=None, clave=CLAVE_ALARMA):
    """Como etiquetado.marcar_nuevas, pero por gestor y saltando las capturas donde el archivo de ese gestor faltó o
    vino dañado: así una captura incompleta no hace que todas las alarmas de la siguiente parezcan nuevas."""
    clave = [c for c in clave if c in df.columns]
    out = df.copy()
    out["_k"] = out[clave].astype(str).agg("|".join, axis=1)
    out["nueva"] = False
    vts = out[["ventana_id", "ventana_ts"]].drop_duplicates("ventana_id").sort_values("ventana_ts")
    invalidas = {}
    if completitud is not None and len(completitud):
        for seg, archivo in SEGMENTO_ARCHIVO.items():
            invalidas[seg] = set(completitud.loc[completitud["faltantes"].astype(str).str.contains(archivo, regex=False),
                                                 "ventana_id"])
    seg_col = "segmento_red" if "segmento_red" in out.columns else None
    grupos = out.groupby(seg_col) if seg_col else [("todo", out)]
    orden = vts["ventana_id"].tolist()
    for seg, g in grupos:
        malas = invalidas.get(seg, set())
        presentes = set(g["ventana_id"])
        validas = [v for v in orden if v not in malas and (completitud is not None or v in presentes)]
        previa = dict(zip(validas[1:], validas[:-1]))           # captura válida anterior de este gestor
        pares = set(zip(g["ventana_id"], g["_k"]))
        pv = g["ventana_id"].map(previa)
        out.loc[g.index, "nueva"] = [not isinstance(p, str) or (p, k) not in pares for p, k in zip(pv, g["_k"])]
    return out.drop(columns="_k")


# ============================================================================================ grupos de dependencia
class _UF:
    def __init__(self, xs):
        self.p = {x: x for x in xs}

    def raiz(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def unir(self, a, b):
        a, b = self.raiz(a), self.raiz(b)
        if a != b:
            self.p[a] = b


def es_noc(A, s):
    """NOC Transporte o NOC Acceso: no es cabecera de otros grupos (regla acordada con el NOC)."""
    return s in A.index and (A.at[s, "estructura"] == "noc" or "NOC" in str(A.at[s, "tipo_nodo"]))


def agrupar_por_cabecera(sitios, A, _cache=None):
    """Agrupa los sitios afectados de una captura por su cabecera. Devuelve lista de (cabecera, set(sitios)).
    Sube por los padres mientras el padre (observable) también esté afectado; los sitios sin equipos gestionados se
    saltan sin cortar la cadena; los vecinos afectados dentro de un mismo anillo se juntan. El NOC (Transporte o
    Acceso) no agrupa a otros sitios: la subida se detiene en el sitio que cuelga del NOC y las alarmas propias del NOC
    forman su propio grupo (sus puertos alarman ante cualquier falla de los anillos y juntarían todo)."""
    cache = _cache if _cache is not None else {}
    afect = {s for s in sitios if pd.notna(s)}
    en_A = {s for s in afect if s in A.index}
    nivel = A["nivel"].to_dict()

    def padres_obs(s):
        if ("po", s) not in cache:
            res = []
            for p in A.at[s, "padres"]:
                if p in A.index and not es_noc(A, p):
                    res.extend([p] if A.at[p, "con_equipos"] else padres_obs(p))
            cache[("po", s)] = res
        return cache[("po", s)]

    def subir(s):
        x, vistos = s, {s}
        while True:
            cand = [p for p in padres_obs(x) if p in afect and p not in vistos]
            if not cand:
                return x
            x = min(cand, key=lambda p: (nivel.get(p, 1e9), str(p)))
            vistos.add(x)
    uf = _UF(afect)
    for s in en_A:
        uf.unir(s, subir(s))
    for u, v, _g in A.attrs.get("aristas_anillo", []):
        if u in afect and v in afect and not es_noc(A, u) and not es_noc(A, v):
            uf.unir(u, v)
    grupos = {}
    for s in afect:
        grupos.setdefault(uf.raiz(s), set()).add(s)
    out = []
    for miembros in grupos.values():
        en = [m for m in miembros if m in A.index]
        cab = (min(en, key=lambda m: (nivel.get(m, 1e9) if pd.notna(nivel.get(m)) else 1e9,
                                      not A.at[m, "es_salida"], str(m))) if en else sorted(map(str, miembros))[0])
        out.append((cab, miembros))
    return sorted(out, key=lambda x: str(x[0]))


def _padres_observables(A, s, cache):
    if ("po", s) not in cache:
        res = []
        for p in (A.at[s, "padres"] if s in A.index else []):
            if p in A.index and not es_noc(A, p):
                res.extend([p] if A.at[p, "con_equipos"] else _padres_observables(A, p, cache))
        cache[("po", s)] = res
    return cache[("po", s)]


def _relacionados(A, cab_ep, sit_ep, cab_new, sit_new, cache):
    """¿El grupo nuevo continúa el episodio abierto? Sí si: misma cabecera, sitios en común, la cabecera nueva está
    AGUAS ARRIBA de la del episodio (la falla escala), o el padre directo (observable) de la cabecera nueva ya está
    afectado en el episodio (efecto tardío aguas abajo). Un grupo aguas abajo pero sin contacto con lo afectado es
    otro episodio."""
    if cab_ep == cab_new or (sit_ep & sit_new):
        return True
    if es_noc(A, cab_ep) or es_noc(A, cab_new):           # el NOC solo continúa su propio episodio
        return False
    if cab_ep in A.index and cab_new in A.index:
        if cab_new in ancestros(A, cab_ep, cache):
            return True
        return any(p in sit_ep for p in _padres_observables(A, cab_new, cache))
    return False


# ============================================================================================ episodios
COLS_EPISODIO = ["episodio_id", "ventana_id", "ventana_ts", "ultima_ventana_ts", "n_capturas", "periodo",
                 "tras_hueco", "cabecera", "red_cabecera", "tipo", "tipo_nodo_cabecera", "estructura_cabecera",
                 "nivel_cabecera", "n_dependientes_cabecera", "n_novedades", "n_alarmas_nuevas", "n_perdidas_conect",
                 "n_persistentes", "n_cronicas", "n_equipos", "n_sitios", "escenario", "caida_masiva", "sitios",
                 "equipos", "segmentos", "primeras_alarmas"]


def construir_episodios(df, G, ev_conect=None, A=None, capturas=None, completitud=None, encadenar=4,
                        min_eventos=2, persist_h=1.0, desfase_h=None, umbral_masivo=3, incluir_reserva=False,
                        raiz=None, verbose=False):
    """Construye los episodios. Devuelve (df_epi, episodios).

    df          : alarmas consolidadas (ingesta) — todas, no solo las nuevas.
    ev_conect   : eventos de src.conectividad.eventos_conectividad (opcional; sin ellos solo cuentan las alarmas).
    capturas    : DataFrame ventana_id, ventana_ts de TODAS las capturas (p. ej. completitud_capturas): así las
                  capturas sin novedades cuentan para el encadenamiento y para detectar huecos.
    completitud : para no marcar como nuevas las alarmas que siguen a una captura incompleta.
    encadenar   : máximo de capturas entre novedades del mismo episodio (sensibilidad: 1, 2, 4).

    df_epi tiene una fila por alarma/evento con: episodio_id (= incidente_id, para el motor y la evaluación), origen
    (nueva | conectividad | persistente | cronica | conectividad_sectorial | recuperacion), candidato, en_cabecera,
    ventana_id (la del episodio = corte de diagnóstico) y ventana_id_original (la captura donde se vio la fila).
    """
    A = A if A is not None else arbol_dependencia(G)
    df = filtrar_reserva(df, incluir_reserva=incluir_reserva, raiz=raiz, verbose=verbose)
    if desfase_h is None:
        desfase_h = detectar_desfase_horas(df)
    # --- 1. novedades: alarmas nuevas con hora dentro de su ventana
    dn = marcar_nuevas_por_gestor(df, completitud)
    nuevas = asignar_tiempo_evento(dn[dn["nueva"]], desfase_h=desfase_h)
    nuevas = nuevas[~nuevas["reaparecida"]].assign(origen="nueva", candidato=True)
    for c, val in (("tolerancia_s", np.nan), ("tipo_evento", "alarma")):
        if c not in nuevas:
            nuevas[c] = val
    nuevas.loc[nuevas["alarmName"].astype(str).eq("CONECTIVIDAD_PERDIDA"), "origen"] = "conectividad"
    partes = [nuevas]
    if ev_conect is not None and len(ev_conect):
        ev = filtrar_reserva(ev_conect, incluir_reserva=incluir_reserva, raiz=raiz, verbose=False)
        fe = eventos_a_filas(ev)
        if len(fe):
            fe["origen"] = np.select([fe["alarmName"].str.endswith("RECUPERADA"), fe["sectorial"].astype(bool)],
                                     ["recuperacion", "conectividad_sectorial"], "conectividad")
            fe["candidato"] = fe["origen"].eq("conectividad")
            partes.append(fe)
    nov = pd.concat(partes, ignore_index=True)
    nov = ubicar_alarmas(nov, G)
    nov = nov[nov["en_grafo"] | nov[COL_SITIO].isin(A.index)].copy()
    # --- 2. capturas, tramos y huecos
    base_caps = capturas if capturas is not None else pd.concat(
        [df[["ventana_id", "ventana_ts"]], nov[["ventana_id", "ventana_ts"]]])
    base_caps = filtrar_reserva(base_caps, incluir_reserva=incluir_reserva, raiz=raiz, verbose=False)
    tr = tramos_capturas(base_caps).set_index("ventana_id")
    nov = nov[nov["ventana_id"].isin(tr.index)]
    nov["captura_idx"] = nov["ventana_id"].map(tr["idx"])
    nov["tramo"] = nov["ventana_id"].map(tr["tramo"])
    # sitios afectados = novedades (incluida la pérdida de conectividad de sectoriales); las recuperaciones no afectan
    afecta = nov["origen"].isin(["nueva", "conectividad", "conectividad_sectorial"])
    # --- 3. grupos por captura + encadenamiento
    cache_anc, cache_g = {}, {}
    abiertos, cerrados, asign = [], [], {}
    for vid, g in nov[afecta].sort_values("captura_idx").groupby("captura_idx", sort=True):
        v = g["ventana_id"].iloc[0]
        idx, tramo = int(vid), int(g["tramo"].iloc[0])
        abiertos_ok = []
        for ep in abiertos:
            (abiertos_ok if (ep["tramo"] == tramo and idx - ep["ultimo"] <= encadenar) else cerrados).append(ep)
        abiertos = abiertos_ok
        for cab, miembros in agrupar_por_cabecera(set(g[COL_SITIO].dropna()), A, cache_g):
            rel = [ep for ep in abiertos if _relacionados(A, ep["cabecera"], ep["sitios"], cab, miembros, cache_anc)]
            if not rel:
                ep = {"id": None, "inicio": v, "inicio_idx": idx, "tramo": tramo, "cabecera": cab, "sitios": set(),
                      "capturas": [], "ultimo": idx}
                abiertos.append(ep)
            else:
                ep = rel[0]
                for otro in rel[1:]:                      # el grupo nuevo une dos episodios abiertos
                    ep["sitios"] |= otro["sitios"]; ep["capturas"] += otro["capturas"]
                    for k, val in list(asign.items()):
                        if val is otro:
                            asign[k] = ep
                    abiertos.remove(otro)
                    ep["cabecera"] = _mas_alta(A, ep["cabecera"], otro["cabecera"], cache_anc)
                ep["cabecera"] = _mas_alta(A, ep["cabecera"], cab, cache_anc)
            ep["sitios"] |= miembros
            ep["ultimo"] = idx
            if v not in ep["capturas"]:
                ep["capturas"].append(v)
            for s in miembros:
                asign[(v, s)] = ep
    episodios_l = sorted({id(e): e for e in list(asign.values())}.values(), key=lambda e: (e["inicio_idx"], str(e["cabecera"])))
    contador = {}
    for e in episodios_l:
        contador[e["inicio"]] = contador.get(e["inicio"], 0) + 1
        e["id"] = f"{e['inicio']}#E{contador[e['inicio']]}"
    nov["episodio_id"] = [asign[(v, s)]["id"] if (v, s) in asign else None
                          for v, s in zip(nov["ventana_id"], nov[COL_SITIO])]
    nov = nov[nov["episodio_id"].notna()].copy()
    # --- 4. persistentes y crónicas de los equipos de la cabecera (en la primera captura del episodio)
    info = {e["id"]: e for e in episodios_l}
    ya = dn[~dn["nueva"]]
    ya_t = ya.assign(_ini=_hora_utc(ya))
    pers = []
    t0_ep = nov[nov["candidato"]].groupby("episodio_id")["t_evento"].min()
    for eid_, e in info.items():
        if eid_ not in t0_ep.index or pd.isna(t0_ep[eid_]):
            continue
        sub = ya_t[(ya_t["ventana_id"] == e["inicio"]) & (ya_t[COL_SITIO] == e["cabecera"])]
        if sub.empty:
            continue
        lim = t0_ep[eid_] - pd.Timedelta(hours=persist_h)
        sub = sub.assign(origen=np.where(sub["_ini"] >= lim, "persistente", "cronica"), episodio_id=eid_,
                         t_evento=sub["_ini"], fuente_t_evento="inicio", tolerancia_s=np.nan, tipo_evento="alarma")
        sub["candidato"] = sub["origen"].eq("persistente")
        pers.append(sub.drop(columns="_ini"))
    if pers:
        p = ubicar_alarmas(pd.concat(pers, ignore_index=True), G)
        p["captura_idx"] = p["ventana_id"].map(tr["idx"]); p["tramo"] = p["ventana_id"].map(tr["tramo"])
        nov = pd.concat([nov, p], ignore_index=True)
    # --- 5. mínimo de novedades
    es_nov = nov["origen"].isin(["nueva", "conectividad"])
    n_nov = nov[es_nov].groupby("episodio_id").size()
    validos = set(n_nov[n_nov >= min_eventos].index)
    descartados = len(info) - len(validos)
    nov = nov[nov["episodio_id"].isin(validos)].copy()
    # --- 6. columnas finales y tabla de episodios
    nov["en_cabecera"] = [nov_s == info[e]["cabecera"] for nov_s, e in zip(nov[COL_SITIO], nov["episodio_id"])]
    nov["ventana_id_original"] = nov["ventana_id"]
    nov["ventana_ts_original"] = nov["ventana_ts"]
    nov["ventana_id"] = nov["episodio_id"].map(lambda e: info[e]["inicio"])
    nov["ventana_ts"] = nov["ventana_id"].map(tr["ventana_ts"])
    nov["incidente_id"] = nov["episodio_id"]
    nov = nov.sort_values(["episodio_id", "t_evento"], kind="mergesort").reset_index(drop=True)
    episodios = _tabla_episodios(nov, info, A, tr, umbral_masivo)
    episodios.attrs.update(desfase_h=desfase_h, encadenar=encadenar, min_eventos=min_eventos, persist_h=persist_h,
                           descartados_por_minimo=descartados)
    nov.attrs["desfase_h"] = desfase_h
    if verbose:
        print(f"Episodios: {len(episodios):,} (descartados por tener < {min_eventos} novedades: {descartados:,}) · "
              f"desfase carpeta→UTC: {desfase_h} h · encadenar ≤ {encadenar} capturas")
    return nov, episodios


def _mas_alta(A, a, b, cache):
    """De dos cabeceras, la que está aguas arriba (o la de menor nivel si no hay relación)."""
    if a == b:
        return a
    if a in A.index and b in A.index:
        if a in ancestros(A, b, cache):
            return a
        if b in ancestros(A, a, cache):
            return b
        na, nb = A.at[a, "nivel"], A.at[b, "nivel"]
        return a if (pd.notna(na) and (pd.isna(nb) or na <= nb)) else b
    return a if a in A.index else b


def _hora_utc(d):
    """Hora de inicio (UTC sin zona) de alarmas ya activas: firstOccurUtc, si no occurUtc."""
    out = pd.Series(pd.NaT, index=d.index, dtype="datetime64[ns]")
    for c in ("firstOccurUtc", "occurUtc"):
        if c in d.columns:
            x = pd.to_datetime(d[c], errors="coerce")
            try:
                x = x.dt.tz_convert(None) if x.dt.tz is not None else x
            except AttributeError:
                pass
            out = out.fillna(x.astype("datetime64[ns]"))
    return out


def _tabla_episodios(nov, info, A, tr, umbral_masivo):
    filas = []
    dep_cache = {}
    for eid_, g in nov.groupby("episodio_id", sort=False):
        e = info[eid_]
        cab = e["cabecera"]
        cand = g[g["candidato"]]
        nuevas = g[g["origen"] == "nueva"]
        perd = g[g["origen"] == "conectividad"]
        if cab not in dep_cache:
            dep_cache[cab] = len(dependientes(A, cab)) if cab in A.index else 0
        n_eq_nov = g[g["origen"].isin(["nueva", "conectividad"])][COL_EQUIPO].nunique()
        caida = perd[COL_EQUIPO].nunique() >= umbral_masivo
        caps = sorted(set(g["ventana_id_original"]), key=lambda v: tr.at[v, "idx"])
        primeras = cand.sort_values("t_evento")["alarmName"].astype(str).head(3).tolist()
        filas.append({
            "episodio_id": eid_, "ventana_id": e["inicio"], "ventana_ts": tr.at[e["inicio"], "ventana_ts"],
            "ultima_ventana_ts": tr.at[caps[-1], "ventana_ts"], "n_capturas": len(caps),
            "periodo": periodo_de(tr.at[e["inicio"], "ventana_ts"]), "tras_hueco": bool(tr.at[e["inicio"], "tras_hueco"]),
            "cabecera": cab, "red_cabecera": A.at[cab, "red"] if cab in A.index else None,
            "tipo": "transporte" if (cab in A.index and A.at[cab, "red"] == "tx") else "acceso",
            "tipo_nodo_cabecera": A.at[cab, "tipo_nodo"] if cab in A.index else None,
            "estructura_cabecera": A.at[cab, "estructura"] if cab in A.index else None,
            "nivel_cabecera": A.at[cab, "nivel"] if cab in A.index else None,
            "n_dependientes_cabecera": dep_cache[cab],
            "n_novedades": len(nuevas) + len(perd), "n_alarmas_nuevas": len(nuevas), "n_perdidas_conect": len(perd),
            "n_persistentes": int((g["origen"] == "persistente").sum()), "n_cronicas": int((g["origen"] == "cronica").sum()),
            "n_equipos": cand[COL_EQUIPO].nunique(), "n_sitios": cand[COL_SITIO].nunique(),
            "escenario": "masivo" if (n_eq_nov >= umbral_masivo or caida) else "puntual", "caida_masiva": bool(caida),
            "sitios": ", ".join(sorted(cand[COL_SITIO].dropna().astype(str).unique())),
            "equipos": ", ".join(sorted(cand[COL_EQUIPO].dropna().astype(str).unique())),
            "segmentos": ", ".join(sorted(g["segmento_red"].dropna().astype(str).unique())) if "segmento_red" in g else "",
            "primeras_alarmas": " → ".join(primeras)})
    t = pd.DataFrame(filas, columns=COLS_EPISODIO)
    t["incidente_id"] = t["episodio_id"]
    return t.sort_values("ventana_ts").reset_index(drop=True)


def candidatos(df_epi):
    """Filas que el motor y los métodos de referencia pueden proponer como primaria."""
    return df_epi[df_epi["candidato"].astype(bool)].copy()


# ============================================================================================ análisis
def sensibilidad_encadenamiento(df, G, valores=(1, 2, 4), **kw):
    """Cuántos episodios salen con cada umbral de encadenamiento (para la tabla de sensibilidad)."""
    filas = []
    for k in valores:
        _, ep = construir_episodios(df, G, encadenar=k, **kw)
        filas.append({"encadenar_capturas": k, "episodios": len(ep), "multicaptura": int((ep["n_capturas"] > 1).sum()),
                      "masivos": int((ep["escenario"] == "masivo").sum()),
                      "novedades_medias": round(float(ep["n_novedades"].mean()), 1) if len(ep) else None,
                      "capturas_max": int(ep["n_capturas"].max()) if len(ep) else 0})
    return pd.DataFrame(filas)


def comparar_con_incidentes(df_epi, df_inc):
    """¿Cómo quedan los incidentes de la v0.2c dentro de los episodios? (enteros en 1 episodio, repartidos, fuera)."""
    k = [COL_EQUIPO, "alarmName", "moi"]
    a = df_epi[df_epi["origen"] == "nueva"].assign(_v=df_epi["ventana_id_original"])
    m = df_inc.merge(a[k + ["_v", "episodio_id"]], left_on=k + ["ventana_id"], right_on=k + ["_v"], how="left")
    por = m.groupby("incidente_id")["episodio_id"].agg(lambda s: s.dropna().nunique())
    fuera = m.groupby("incidente_id")["episodio_id"].agg(lambda s: s.isna().mean())
    return pd.DataFrame([{"incidentes_v02c": len(por), "en_un_solo_episodio": int((por == 1).sum()),
                          "repartidos_en_varios": int((por > 1).sum()), "fuera_de_episodios": int((por == 0).sum()),
                          "%_alarmas_de_incidentes_fuera": round(100 * float(fuera.mean()), 1) if len(fuera) else None,
                          "episodios_v03": df_epi["episodio_id"].nunique()}])


def conteos_plan(episodios, capturas=None):
    """Tablas de conteo para el plan (sección 4.4): por día, por gestor y por escenario. Solo conteos."""
    ep = episodios.copy()
    ep["dia"] = pd.to_datetime(ep["ventana_ts"]).dt.date
    por_dia = ep.groupby("dia").agg(episodios=("episodio_id", "size"),
                                    masivos=("escenario", lambda s: int((s == "masivo").sum())),
                                    puntuales=("escenario", lambda s: int((s == "puntual").sum())),
                                    tras_hueco=("tras_hueco", "sum"),
                                    transporte=("tipo", lambda s: int((s == "transporte").sum())),
                                    acceso=("tipo", lambda s: int((s == "acceso").sum())))
    if capturas is not None and len(capturas):
        c = capturas.assign(dia=pd.to_datetime(capturas["ventana_ts"]).dt.date).groupby("dia").size().rename("capturas")
        por_dia = c.to_frame().join(por_dia, how="left").fillna(0).astype(int)
    seg = ep.assign(segmento=ep["segmentos"].str.split(", ")).explode("segmento")
    por_gestor = (seg.groupby("segmento").agg(episodios=("episodio_id", "nunique"),
                                              masivos=("escenario", lambda s: int((s == "masivo").sum())))
                  .reset_index())
    por_escenario = (ep.groupby(["periodo", "tipo", "escenario"]).size().rename("episodios").reset_index())
    return {"por_dia": por_dia.reset_index(), "por_gestor": por_gestor, "por_escenario": por_escenario}


# ============================================================================================ congelamiento
def _huella_codigo(raiz):
    h = hashlib.sha1()
    for p in sorted(glob.glob(os.path.join(raiz, "src", "*.py"))):
        with open(p, "rb") as f:
            h.update(f.read().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def congelar_protocolo(raiz=None, notas="", parametros=None):
    """Congela el protocolo: escribe config/protocolo_congelado.json con la fecha, la huella del código (src/*.py) y
    los parámetros. Desde ese momento se puede usar la reserva de prueba (incluir_reserva=True). El archivo no tiene
    datos del operador y SÍ se versiona: es la evidencia pública de que el protocolo se fijó antes de mirar la prueba."""
    raiz = raiz or RAIZ_REPO
    ruta = os.path.join(raiz, ARCHIVO_CONGELADO)
    if os.path.exists(ruta):
        raise FileExistsError(f"El protocolo ya está congelado ({ruta}). No se sobrescribe.")
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    reg = {"congelado": datetime.now().isoformat(timespec="seconds"), "corte_reserva": str(CORTE_RESERVA),
           "huella_codigo": _huella_codigo(raiz), "parametros": parametros or {}, "notas": notas}
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    return reg


def estado_protocolo(raiz=None):
    """¿Está congelado? ¿Cambió el código desde entonces? (aviso, no bloqueo)."""
    raiz = raiz or RAIZ_REPO
    ruta = os.path.join(raiz, ARCHIVO_CONGELADO)
    if not os.path.exists(ruta):
        return {"congelado": False, "corte_reserva": str(CORTE_RESERVA)}
    with open(ruta, encoding="utf-8") as f:
        reg = json.load(f)
    reg["codigo_sin_cambios"] = reg.get("huella_codigo") == _huella_codigo(raiz)
    return reg
