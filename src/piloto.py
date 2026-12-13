# -*- coding: utf-8 -*-
"""
Piloto del protocolo de etiquetado (Anexo E del plan) · v0.3.

19 paquetes del período de DESARROLLO: 6 episodios masivos, 6 puntuales, 6 capturas limpias (sin episodios) y 1
captura incompleta. Dos expertos los etiquetan de forma independiente (un archivo por experto, en distinto orden);
las diferencias se adjudican y, si hace falta, decide un tercer experto. Los episodios del piloto NO entran a la prueba
final (son de desarrollo).

Confidencialidad: las planillas solo llevan SEUDÓNIMOS estables (S-001 sitios, E-0001 equipos, G-01 anillos/clusters) y
sin IP. La tabla de correspondencias (seudónimo ↔ nombre real) queda en data/interim/PRIVADO_correspondencias.xlsx
(no versionado): se consulta solo en la máquina autorizada, bajo custodia del coordinador, sin copiarla.

Uso:
    from src.piloto import seleccionar_piloto, generar_paquetes, leer_fichas, planilla_adjudicacion, verdad_desde_adjudicacion
"""
import os
import re

import numpy as np
import pandas as pd

try:
    from .etiquetado import COL_EQUIPO, COL_SITIO, kappa_cohen
except ImportError:
    from etiquetado import COL_EQUIPO, COL_SITIO, kappa_cohen

SEED = 42
ESTADOS = ["confirmada y observable", "probable", "indeterminada", "primaria fuera de captura",
           "sin alarmas observadas", "captura incompleta"]
ROLES = ["primaria", "consecuencia", "independiente", "persistente ajena"]
SI_NO = '"Sí,No"'
SI_NO_NA = '"Sí,No,No aplica"'
PATRON_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # carpeta del repositorio
RUTA_CORRESP = os.path.join(_RAIZ, "data", "interim", "PRIVADO_correspondencias.xlsx")   # data/ no se versiona
RUTA_MAPA = os.path.join(_RAIZ, "data", "interim", "PRIVADO_piloto_eventos.parquet")


# ============================================================================================ seudónimos
class Seudonimos:
    """Seudónimos ESTABLES: se guardan en la tabla privada y los nuevos se agregan al final (nunca se renumera)."""

    def __init__(self, ruta=RUTA_CORRESP):
        self.ruta = ruta
        self.t = {"sitios": {}, "equipos": {}, "grupos": {}}
        self.extra = {"sitios": {}, "equipos": {}, "grupos": {}}
        if os.path.exists(ruta):
            for hoja in self.t:
                try:
                    d = pd.read_excel(ruta, sheet_name=hoja, dtype=str)
                    self.t[hoja] = dict(zip(d["real"], d["seudonimo"]))
                    self.extra[hoja] = {r: {k: v for k, v in fila.items() if k not in ("real", "seudonimo")}
                                        for r, fila in zip(d["real"], d.to_dict("records"))}
                except ValueError:
                    pass

    _fmt = {"sitios": "S-{:03d}", "equipos": "E-{:04d}", "grupos": "G-{:02d}"}

    def de(self, hoja, real, **extra):
        if real is None or (isinstance(real, float) and np.isnan(real)) or str(real) in ("", "nan", "None"):
            return ""
        real = str(real).strip()
        if real not in self.t[hoja]:
            self.t[hoja][real] = self._fmt[hoja].format(len(self.t[hoja]) + 1)
        if extra:
            self.extra[hoja].setdefault(real, {}).update({k: v for k, v in extra.items() if v is not None})
        return self.t[hoja][real]

    def sitio(self, s, **kw):
        return self.de("sitios", s, **kw)

    def equipo(self, e, **kw):
        return self.de("equipos", e, **kw)

    def grupo(self, g):
        return self.de("grupos", g)

    def limpiar_texto(self, txt):
        """Quita IP y reemplaza nombres reales (equipos, sitios, grupos) por su seudónimo."""
        if txt is None or (isinstance(txt, float) and np.isnan(txt)):
            return ""
        s = PATRON_IP.sub("[IP]", str(txt))
        if not hasattr(self, "_re") or self._n_re != sum(map(len, self.t.values())):
            pares = sorted(((r, p) for h in self.t.values() for r, p in h.items() if len(r) >= 4),
                           key=lambda x: -len(x[0]))
            self._map = dict(pares)
            self._re = re.compile("|".join(re.escape(r) for r, _ in pares)) if pares else None
            self._n_re = sum(map(len, self.t.values()))
        return self._re.sub(lambda m: self._map[m.group(0)], s) if self._re else s

    def guardar(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.ruta)), exist_ok=True)
        with pd.ExcelWriter(self.ruta) as w:
            pd.DataFrame([{"AVISO": "PRIVADO. Solo en la máquina autorizada, bajo custodia del coordinador. "
                                    "No copiar, imprimir, fotografiar ni enviar."}]).to_excel(w, sheet_name="LEEME", index=False)
            for hoja, m in self.t.items():
                filas = [{"seudonimo": p, "real": r, **self.extra[hoja].get(r, {})} for r, p in m.items()]
                pd.DataFrame(filas, columns=None if filas else ["seudonimo", "real"]).to_excel(w, sheet_name=hoja, index=False)
        return self.ruta


# ============================================================================================ selección
def seleccionar_piloto(episodios, df_epi, completitud, n_masivos=6, n_puntuales=6, n_limpias=6, n_incompletas=1,
                       semilla=SEED):
    """Elige los paquetes SOLO del período de desarrollo. Masivos y puntuales se reparten entre transporte y acceso;
    las capturas limpias se reparten entre días distintos. Devuelve una fila por paquete (clase oculta a los expertos)."""
    rng = np.random.default_rng(semilla)
    ep = episodios[episodios["periodo"] == "desarrollo"]
    comp = completitud.copy()
    try:
        from .ingesta import periodo_de
    except ImportError:
        from ingesta import periodo_de
    comp = comp[periodo_de(comp["ventana_ts"]) == "desarrollo"]

    def elegir(pool, n):
        if not len(pool) or n <= 0:
            return pool.head(0)
        partes, por_tipo = [], pool.groupby("tipo")
        cuota = {t: n // por_tipo.ngroups + (1 if k < n % por_tipo.ngroups else 0) for k, (t, _) in enumerate(por_tipo)}
        for t, g in por_tipo:
            k = min(cuota[t], len(g))
            partes.append(g.iloc[rng.choice(len(g), size=k, replace=False)])
        sel = pd.concat(partes)
        faltan = n - len(sel)
        if faltan > 0:                                   # completar con lo que quede
            resto = pool.drop(sel.index)
            sel = pd.concat([sel, resto.iloc[rng.choice(len(resto), size=min(faltan, len(resto)), replace=False)]])
        return sel
    filas = []
    for _, r in elegir(ep[ep["escenario"] == "masivo"], n_masivos).iterrows():
        filas.append({"clase": "masivo", "episodio_id": r["episodio_id"], "ventana_id": r["ventana_id"]})
    for _, r in elegir(ep[ep["escenario"] == "puntual"], n_puntuales).iterrows():
        filas.append({"clase": "puntual", "episodio_id": r["episodio_id"], "ventana_id": r["ventana_id"]})
    con_epi = set(df_epi["ventana_id_original"]) if len(df_epi) else set()
    limpias = comp[comp["completa"] & ~comp["ventana_id"].isin(con_epi)].copy()
    if len(limpias):
        limpias["dia"] = limpias["ventana_ts"].dt.date
        dias = list(limpias["dia"].unique())
        rng.shuffle(dias)
        for d in dias[:n_limpias]:
            g = limpias[limpias["dia"] == d]
            filas.append({"clase": "limpia", "episodio_id": None, "ventana_id": g["ventana_id"].iloc[rng.integers(len(g))]})
        faltan = n_limpias - min(n_limpias, len(dias))
        if faltan > 0:
            resto = limpias[~limpias["ventana_id"].isin([f["ventana_id"] for f in filas])]
            for v in resto["ventana_id"].iloc[rng.choice(len(resto), size=min(faltan, len(resto)), replace=False)]:
                filas.append({"clase": "limpia", "episodio_id": None, "ventana_id": v})
    inc = comp[~comp["completa"]]
    for v in inc["ventana_id"].iloc[rng.choice(len(inc), size=min(n_incompletas, len(inc)), replace=False)] if len(inc) else []:
        e = ep[ep["ventana_id"] == v]
        filas.append({"clase": "incompleta", "episodio_id": e["episodio_id"].iloc[0] if len(e) else None, "ventana_id": v})
    sel = pd.DataFrame(filas)
    sel = sel.iloc[rng.permutation(len(sel))].reset_index(drop=True)
    sel.insert(0, "paquete_id", [f"P{k + 1:02d}" for k in range(len(sel))])
    sel.attrs["faltantes"] = {"masivo": n_masivos - int((sel["clase"] == "masivo").sum()),
                              "puntual": n_puntuales - int((sel["clase"] == "puntual").sum()),
                              "limpia": n_limpias - int((sel["clase"] == "limpia").sum()),
                              "incompleta": n_incompletas - int((sel["clase"] == "incompleta").sum())}
    return sel


# ============================================================================================ contenido de los paquetes
def _local(t, desfase_h):
    t = pd.to_datetime(t)
    return t + pd.Timedelta(hours=desfase_h)


def contenido_paquetes(sel, df_epi, episodios, A, df_alarmas, conect, completitud, desfase_h, seud=None,
                       contexto_capturas=2):
    """Arma las tablas de los paquetes (con seudónimos). Devuelve dict de DataFrames + el mapa privado de eventos."""
    seud = seud or Seudonimos()
    try:
        from .episodios import marcar_nuevas_por_gestor
        from .etiquetado import asignar_tiempo_evento
    except ImportError:
        from episodios import marcar_nuevas_por_gestor
        from etiquetado import asignar_tiempo_evento
    comp = completitud.set_index("ventana_id")
    orden_caps = completitud.sort_values("ventana_ts")["ventana_id"].tolist()
    pos = {v: k for k, v in enumerate(orden_caps)}

    def S(s):
        tn = A.at[s, "tipo_nodo"] if s in A.index else None
        return seud.sitio(s, tipo_nodo=tn, red=A.at[s, "red"] if s in A.index else None)

    def E(e, sitio=None, rol=None):
        return seud.equipo(e, sitio=S(sitio) if sitio else None, rol=rol)

    resumen, alarmas, deps, conn, mapa = [], [], [], [], []
    for _, p in sel.iterrows():
        pid, v0 = p["paquete_id"], p["ventana_id"]
        if pd.notna(p["episodio_id"]) and p["episodio_id"]:
            ev = df_epi[df_epi["episodio_id"] == p["episodio_id"]].copy()
            epi = episodios.set_index("episodio_id").loc[p["episodio_id"]]
            caps = sorted(set(ev["ventana_id_original"]), key=lambda x: pos.get(x, 0))
        else:                                             # captura limpia / incompleta sin episodio: sus novedades aisladas
            sub = df_alarmas[df_alarmas["ventana_id"].isin([orden_caps[max(pos[v0] - 1, 0)], v0])]
            dn = marcar_nuevas_por_gestor(sub, completitud)
            ev = dn[(dn["ventana_id"] == v0) & dn["nueva"]]
            ev = asignar_tiempo_evento(ev, desfase_h=desfase_h) if len(ev) else ev.assign(t_evento=pd.NaT)
            ev = ev.assign(origen="nueva", candidato=True, en_cabecera=False, ventana_id_original=v0)
            epi, caps = None, [v0]
        k0, k1 = pos.get(caps[0], 0), pos.get(caps[-1], 0)
        resumen.append({"paquete_id": pid,
                        "corte_diagnostico_(hora_local)": comp.at[caps[0], "ventana_ts"],
                        "ultima_captura": comp.at[caps[-1], "ventana_ts"], "capturas": len(caps),
                        "tras_hueco": bool(epi["tras_hueco"]) if epi is not None else None,
                        "cabecera": S(epi["cabecera"]) if epi is not None else "",
                        "tipo_nodo_cabecera": epi["tipo_nodo_cabecera"] if epi is not None else "",
                        "red": epi["tipo"] if epi is not None else "",
                        "estructura": epi["estructura_cabecera"] if epi is not None else "",
                        "eventos": len(ev),
                        "archivos_faltantes_en_el_corte": comp.at[caps[0], "faltantes"] or "ninguno"})
        ev = ev.sort_values("t_evento", kind="mergesort")
        for j, (_, r) in enumerate(ev.iterrows(), 1):
            evento_id = f"{pid}-{j:03d}"
            t = r.get("t_evento")
            alarmas.append({
                "paquete_id": pid, "evento_id": evento_id,
                "captura_(hora_local)": comp.at[r["ventana_id_original"], "ventana_ts"] if r["ventana_id_original"] in comp.index else None,
                "hora_evento_(local)": _local(t, desfase_h) if pd.notna(t) else None,
                "origen": r.get("origen"), "candidata": "Sí" if r.get("candidato") else "No",
                "sitio": S(r.get(COL_SITIO)), "tipo_nodo": A.at[r.get(COL_SITIO), "tipo_nodo"] if r.get(COL_SITIO) in A.index else "",
                "en_cabecera": "Sí" if r.get("en_cabecera") else "No",
                "equipo": E(r.get(COL_EQUIPO), r.get(COL_SITIO), r.get("rol_equipo")), "rol_equipo": r.get("rol_equipo"),
                "alarma": r.get("alarmName"), "severidad": r.get("severidad_txt"),
                "causa_probable": seud.limpiar_texto(r.get("probableCause")),
                "objeto_(moi)": seud.limpiar_texto(r.get("moi")),
                "inicio_si_persistente_(local)": (_local(t, desfase_h) if r.get("origen") in ("persistente", "cronica")
                                                  and pd.notna(t) else None)})
            mapa.append({"paquete_id": pid, "evento_id": evento_id, "clase": p["clase"],
                         "episodio_id": p["episodio_id"] if pd.notna(p["episodio_id"]) else None,
                         "equipo": r.get(COL_EQUIPO), "sitio": r.get(COL_SITIO), "alarma": r.get("alarmName"),
                         "origen": r.get("origen"), "en_cabecera": bool(r.get("en_cabecera"))})
        # dependencias (solo con seudónimos)
        if epi is not None:
            cab = epi["cabecera"]
            ruta = A.at[cab, "ruta"] if cab in A.index else [cab]
            deps.append({"paquete_id": pid, "que": "ruta de la cabecera al NOC",
                         "detalle": " → ".join(f"{S(x)} ({A.at[x, 'tipo_nodo'] if x in A.index else '?'})" for x in ruta)})
            if cab in A.index and A.at[cab, "grupo"]:
                deps.append({"paquete_id": pid, "que": "estructura de la cabecera",
                             "detalle": f"{A.at[cab, 'estructura']} {seud.grupo(A.at[cab, 'grupo'])} · salida(s): "
                                        + ", ".join(S(x) for x in A.at[cab, "salidas_grupo"])})
            for s in sorted(set(ev[COL_SITIO].dropna()), key=lambda x: (A.at[x, "nivel"] if x in A.index else 99, str(x))):
                if s in A.index:
                    deps.append({"paquete_id": pid, "que": f"sitio afectado {S(s)}",
                                 "detalle": f"{A.at[s, 'tipo_nodo']} · nivel {A.at[s, 'nivel']} · depende de: "
                                            + (", ".join(S(x) for x in A.at[s, "padres"]) or "—")
                                            + (" · ES LA CABECERA" if s == cab else "")})
        # conectividad: equipos de los sitios del paquete, capturas del episodio ± contexto
        if conect is not None and len(conect) and len(ev):
            sitios = set(ev[COL_SITIO].dropna())
            ventana = orden_caps[max(k0 - contexto_capturas, 0): k1 + contexto_capturas + 1]
            c = conect[conect["CODIGO DE NODO"].isin(sitios) & conect["ventana_id"].isin(ventana) & conect["en_inventario"]]
            if len(c):
                c = c.sort_values("ventana_ts")
                for (e, st), g in c.groupby(["NOMBRE DE EQUIPO EN RED", "CODIGO DE NODO"], sort=False):
                    est = g["estado"].tolist()
                    hs = g["ventana_ts"].dt.strftime("%d/%m %H:%M").tolist()
                    perd = [h for k, h in enumerate(hs) if k and est[k] == "Interrupted" and est[k - 1] == "Normal"]
                    recu = [h for k, h in enumerate(hs) if k and est[k] == "Normal" and est[k - 1] == "Interrupted"]
                    conn.append({"paquete_id": pid, "sitio": S(st), "equipo": E(e, st),
                                 "perdida_en_captura": ", ".join(perd) or "—", "recuperacion_en_captura": ", ".join(recu) or "—",
                                 "secuencia (N = Normal, I = Interrupted)": " | ".join(
                                     f"{h} {'I' if x == 'Interrupted' else 'N' if x == 'Normal' else '?'}" for h, x in zip(hs, est))})
    return ({"Resumen": pd.DataFrame(resumen), "Alarmas": pd.DataFrame(alarmas), "Dependencias": pd.DataFrame(deps),
             "Conectividad": pd.DataFrame(conn)}, pd.DataFrame(mapa), seud)


# ============================================================================================ planillas Excel
INSTRUCCIONES = [
    ("Etiquetado de alarmas primarias — PILOTO (protocolo del Anexo E)", "t"),
    ("", ""),
    ("Trabaje solo. No comente los paquetes con el otro experto hasta la adjudicación.", "b"),
    ("Los equipos y sitios aparecen con SEUDÓNIMOS (S-001, E-0001). Si necesita el nombre real, consulte la tabla de "
     "correspondencias en la máquina autorizada, con el coordinador. No la copie ni anote nombres reales en esta planilla.", ""),
    ("", ""),
    ("Cómo revisar cada paquete (igual que en el NOC)", "h"),
    ("1. Lea el paquete en la hoja «Resumen»: corte de diagnóstico (primera captura en que se vio), cabecera del grupo de "
     "dependencia, si es «tras hueco» (primera captura después de más de 1 hora sin capturas) y si faltan archivos.", ""),
    ("2. En «Dependencias» vea la ruta de la cabecera al NOC y de quién depende cada sitio afectado.", ""),
    ("3. En «Alarmas» (filtre por paquete) revise las alarmas en orden de hora: nuevas, pérdidas de conectividad, "
     "persistentes de la cabecera (empezaron ≤ 1 h antes) y crónicas (más antiguas, solo de contexto).", ""),
    ("4. En «Conectividad» confirme qué equipos perdieron la gestión y cuándo (Interrupted = sin conectividad).", ""),
    ("5. Con la configuración y los manuales, decida la(s) alarma(s) PRIMARIA(S): la alarma observada que mejor indica "
     "dónde empezó la falla (no la causa física). Puede ser más de una (conjunto primario).", ""),
    ("6. En «Alarmas», columna amarilla «rol»: marque cada alarma como primaria, consecuencia, independiente o "
     "persistente ajena. Deje en blanco las que no pueda clasificar.", ""),
    ("7. En «Fichas», complete la fila del paquete (columnas amarillas).", ""),
    ("", ""),
    ("Estados (columna «estado»)", "h"),
    ("confirmada y observable: la primaria está entre las alarmas del paquete y cumple los criterios a, b y c.", ""),
    ("probable: hay una primaria plausible, pero falta algún criterio.", ""),
    ("indeterminada: no se puede decidir con la información disponible.", ""),
    ("primaria fuera de captura: la falla empezó antes del corte o durante un hueco y la primaria no se observa.", ""),
    ("sin alarmas observadas: no hay falla real en el paquete (ruido, mantenimiento o alarmas sin impacto).", ""),
    ("captura incompleta: faltan archivos de la captura y eso impide decidir.", ""),
    ("", ""),
    ("Criterios de confirmación (Sí / No / No aplica)", "h"),
    ("a) La primaria es la más temprana entre las candidatas compatibles (con tolerancia de 30 s; 15 min para la pérdida "
     "de conectividad, que se ve recién en la captura).", ""),
    ("b) Las demás alarmas están aguas abajo de la primaria según las dependencias verificadas.", ""),
    ("c) El manual o la configuración explican los efectos observados a partir de la primaria.", ""),
    ("(d) — coincidencia de los dos expertos — se calcula en la adjudicación; no se llena aquí.)", ""),
    ("", ""),
    ("Otros campos", "h"),
    ("mezcla: Sí si el paquete junta fallas independientes. fragmentado: Sí si la falla sigue en otro paquete o captura.", ""),
    ("tiempo_min: minutos que le tomó el paquete. comentario: dudas sobre el protocolo, la planilla o el paquete.", ""),
]


def _escribir_planilla(ruta, tablas, orden, experto):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.worksheet.datavalidation import DataValidation
    F = "Arial"
    cab = PatternFill("solid", fgColor="0B5D8F")
    amarillo = PatternFill("solid", fgColor="FFF2CC")
    fino = Side(style="thin", color="D9E2EA")
    borde = Border(left=fino, right=fino, top=fino, bottom=fino)
    wb = Workbook()
    ws = wb.active; ws.title = "Instrucciones"
    for i, (t, est) in enumerate(INSTRUCCIONES + [("", ""), (f"Planilla del experto {experto}.", "b")], 1):
        c = ws.cell(row=i, column=1, value=t)
        c.font = Font(name=F, bold=est in ("t", "h", "b"), size=13 if est == "t" else 11 if est == "h" else 10,
                      color="0B5D8F" if est == "h" else None)
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 115

    def hoja(nombre, df, llenar=(), listas=None, anchos=None, fechas=()):
        ws = wb.create_sheet(nombre)
        cols = list(df.columns) + [c for c in llenar if c not in df.columns]
        ws.append(cols)
        for fila in df.itertuples(index=False):
            vals = []
            for v in fila:
                if isinstance(v, pd.Timestamp):
                    v = v.to_pydatetime()
                elif v is not None and not isinstance(v, (str, int, float, bool)) and not hasattr(v, "year"):
                    v = str(v)
                try:
                    if pd.isna(v):
                        v = None
                except (TypeError, ValueError):
                    pass
                vals.append(v)
            ws.append(vals + [None] * (len(cols) - len(df.columns)))
        n = ws.max_row
        for j, c in enumerate(cols, 1):
            h = ws.cell(row=1, column=j)
            h.font = Font(name=F, bold=True, color="FFFFFF"); h.fill = cab
            h.alignment = Alignment(wrap_text=True, vertical="center")
            ws.column_dimensions[h.column_letter].width = (anchos or {}).get(c, 16)
            for i in range(2, n + 1):
                x = ws.cell(row=i, column=j)
                x.font = Font(name=F, size=10); x.border = borde
                x.alignment = Alignment(wrap_text=True, vertical="top")
                if c in llenar:
                    x.fill = amarillo
                if c in fechas:
                    x.number_format = "dd/mm/yyyy hh:mm:ss"
        letra = {c: ws.cell(row=1, column=j).column_letter for j, c in enumerate(cols, 1)}
        for c, formula in (listas or {}).items():
            dv = DataValidation(type="list", formula1=formula, allow_blank=True)
            ws.add_data_validation(dv)
            dv.add(f"{letra[c]}2:{letra[c]}{max(n, 2)}")
        ws.freeze_panes = "B2"
        if n > 1:
            ws.auto_filter.ref = ws.dimensions
        return ws

    rk = {p: k for k, p in enumerate(orden)}
    ordenar = lambda d: d.sort_values("paquete_id", key=lambda s: s.map(rk), kind="mergesort") if len(d) else d
    hoja("Resumen", ordenar(tablas["Resumen"]), anchos={"archivos_faltantes_en_el_corte": 40, "cabecera": 10},
         fechas=("corte_diagnostico_(hora_local)", "ultima_captura"))
    fichas = ordenar(tablas["Resumen"][["paquete_id"]].copy())
    fichas.insert(1, "experto", experto)
    hoja("Fichas", fichas,
         llenar=["estado", "criterio_a", "criterio_b", "criterio_c", "confianza", "mezcla", "fragmentado",
                 "tiempo_min", "comentario"],
         listas={"estado": '"' + ",".join(ESTADOS) + '"', "criterio_a": SI_NO_NA, "criterio_b": SI_NO_NA,
                 "criterio_c": SI_NO_NA, "confianza": '"Alta,Media,Baja"', "mezcla": SI_NO, "fragmentado": SI_NO},
         anchos={"estado": 26, "comentario": 50})
    hoja("Alarmas", ordenar(tablas["Alarmas"]), llenar=["rol"], listas={"rol": '"' + ",".join(ROLES) + '"'},
         anchos={"causa_probable": 30, "objeto_(moi)": 34, "alarma": 28, "rol": 18},
         fechas=("captura_(hora_local)", "hora_evento_(local)", "inicio_si_persistente_(local)"))
    hoja("Dependencias", ordenar(tablas["Dependencias"]), anchos={"que": 28, "detalle": 110})
    if len(tablas["Conectividad"]):
        hoja("Conectividad", ordenar(tablas["Conectividad"]),
             anchos={"secuencia (N = Normal, I = Interrupted)": 120, "perdida_en_captura": 18, "recuperacion_en_captura": 18})
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    wb.save(ruta)
    return ruta


def generar_paquetes(sel, df_epi, episodios, A, df_alarmas, conect, completitud, desfase_h, carpeta,
                     expertos=("A", "B"), semilla=SEED):
    """Genera una planilla por experto (mismos paquetes, distinto orden), guarda el mapa privado de eventos y
    actualiza la tabla privada de correspondencias. Devuelve las rutas."""
    tablas, mapa, seud = contenido_paquetes(sel, df_epi, episodios, A, df_alarmas, conect, completitud, desfase_h)
    rng = np.random.default_rng(semilla)
    rutas = {}
    for x in expertos:
        orden = list(sel["paquete_id"].iloc[rng.permutation(len(sel))])
        rutas[x] = _escribir_planilla(os.path.join(carpeta, f"piloto_experto_{x}.xlsx"), tablas, orden, x)
    os.makedirs(os.path.dirname(os.path.abspath(RUTA_MAPA)), exist_ok=True)
    mapa.to_parquet(RUTA_MAPA, index=False)
    sel.to_csv(os.path.join(os.path.dirname(RUTA_MAPA), "PRIVADO_piloto_seleccion.csv"), index=False)
    rutas["correspondencias"] = seud.guardar()
    rutas["mapa_eventos"] = RUTA_MAPA
    return rutas, tablas


# ============================================================================================ lectura y adjudicación
def leer_fichas(rutas):
    """Lee las planillas devueltas. `rutas`: {"A": ruta, "B": ruta}. Devuelve (fichas, roles)."""
    fichas, roles = [], []
    for x, r in rutas.items():
        f = pd.read_excel(r, sheet_name="Fichas", dtype={"paquete_id": str}).assign(experto=x)
        a = pd.read_excel(r, sheet_name="Alarmas", dtype={"paquete_id": str, "evento_id": str})
        fichas.append(f)
        roles.append(a[["paquete_id", "evento_id", "rol"]].assign(experto=x))
    return pd.concat(fichas, ignore_index=True), pd.concat(roles, ignore_index=True)


def _conj(roles, x):
    r = roles[(roles["experto"] == x) & (roles["rol"].astype(str).str.strip().str.lower() == "primaria")]
    return r.groupby("paquete_id")["evento_id"].apply(lambda s: ",".join(sorted(s)))


def metricas_piloto(fichas, roles, mapa=None):
    """Lo que el piloto debe medir: tiempo por paquete, acuerdo entre expertos (estado, equipo primario, conjunto),
    estados y dudas. Solo conteos."""
    xs = sorted(fichas["experto"].unique())
    if len(xs) < 2:
        return {}
    a, b = xs[:2]
    fa, fb = fichas[fichas["experto"] == a].set_index("paquete_id"), fichas[fichas["experto"] == b].set_index("paquete_id")
    comunes = fa.index.intersection(fb.index)
    ca, cb = _conj(roles, a).reindex(comunes).fillna(""), _conj(roles, b).reindex(comunes).fillna("")
    out = {"paquetes": len(comunes),
           "tiempo_medio_min": round(float(pd.to_numeric(fichas["tiempo_min"], errors="coerce").mean()), 1),
           "kappa_estado": kappa_cohen(fa.loc[comunes, "estado"], fb.loc[comunes, "estado"]),
           "acuerdo_estado": round(float((fa.loc[comunes, "estado"].astype(str) == fb.loc[comunes, "estado"].astype(str)).mean()), 3),
           "acuerdo_conjunto_primario": round(float((ca == cb).mean()), 3),
           "paquetes_con_mezcla": int((fichas["mezcla"].astype(str).str.lower().str.startswith("s")).sum()),
           "paquetes_fragmentados": int((fichas["fragmentado"].astype(str).str.lower().str.startswith("s")).sum()),
           "estados": fichas["estado"].value_counts().to_dict()}
    if mapa is not None and len(mapa):
        eq = mapa.set_index("evento_id")["equipo"]
        ea = ca.map(lambda s: ",".join(sorted({str(eq.get(e)) for e in s.split(",") if e})))
        eb = cb.map(lambda s: ",".join(sorted({str(eq.get(e)) for e in s.split(",") if e})))
        out["kappa_equipo_primario"] = kappa_cohen(ea, eb)
    return out


def planilla_adjudicacion(fichas, roles, ruta):
    """Planilla para el adjudicador: lado a lado las respuestas de A y B; donde coinciden, la decisión final ya viene
    llena (se puede corregir). Aplica la regla: «confirmada y observable» exige a, b y c = Sí en ambos y coincidencia."""
    xs = sorted(fichas["experto"].unique())[:2]
    a, b = xs
    fa, fb = fichas[fichas["experto"] == a].set_index("paquete_id"), fichas[fichas["experto"] == b].set_index("paquete_id")
    ca, cb = _conj(roles, a), _conj(roles, b)
    filas = []
    for p in sorted(fa.index.union(fb.index)):
        ea, eb = fa.at[p, "estado"] if p in fa.index else None, fb.at[p, "estado"] if p in fb.index else None
        pa, pb = ca.get(p, ""), cb.get(p, "")
        crit = all(str(f.at[p, c]).lower().startswith("s") for f in (fa, fb) if p in f.index
                   for c in ("criterio_a", "criterio_b", "criterio_c"))
        coincide = (ea == eb) and (pa == pb)
        final = ea if coincide else None
        if final == "confirmada y observable" and not crit:
            final = "probable"
        filas.append({"paquete_id": p, f"estado_{a}": ea, f"estado_{b}": eb, f"primarias_{a}": pa, f"primarias_{b}": pb,
                      "coinciden": "Sí" if coincide else "No", "criterios_abc_ambos": "Sí" if crit else "No",
                      "estado_final": final, "primarias_final": pa if coincide else None,
                      "decidio": "acuerdo" if coincide else None, "comentario": None})
    t = pd.DataFrame(filas)
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    t.to_excel(ruta, index=False, sheet_name="Adjudicacion")
    return t


def verdad_desde_adjudicacion(ruta_adj, mapa=None):
    """Verdad por episodio para evaluar (src.evaluacion.evaluar_conjunto): incidente_id = episodio_id, estado,
    conjunto = {(equipo real, alarma)}, primaria_en_cabecera."""
    mapa = mapa if mapa is not None else pd.read_parquet(RUTA_MAPA)
    adj = pd.read_excel(ruta_adj, sheet_name="Adjudicacion", dtype=str)
    m = mapa.set_index("evento_id")
    filas = []
    for _, r in adj.iterrows():
        ids = [e.strip() for e in str(r.get("primarias_final") or "").split(",") if e.strip() and e.strip() != "nan"]
        epi = mapa.loc[mapa["paquete_id"] == r["paquete_id"], "episodio_id"].dropna()
        if not len(epi):
            continue
        conj = {(m.at[e, "equipo"], m.at[e, "alarma"]) for e in ids if e in m.index}
        filas.append({"incidente_id": epi.iloc[0], "paquete_id": r["paquete_id"], "estado": r.get("estado_final"),
                      "conjunto": conj, "primaria_en_cabecera": all(m.at[e, "en_cabecera"] for e in ids if e in m.index)
                      if ids else None})
    return pd.DataFrame(filas)
