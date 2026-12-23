"""Instrumentos de las verificaciones HE1, HE2, HE3 y HE5 (plan v05, Anexo F). Genera planillas para llenar a mano.

Los archivos se escriben en reports/verificaciones/ con prefijo INTERNO_ (pueden contener nombres reales de equipos
y sitios para que el experto los ubique en el gestor): NO se versionan ni se comparten fuera del equipo autorizado.
Este módulo vive en tools/ (fuera de src/) para no alterar la huella del protocolo congelado."""
import re
import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

SEMILLA = 42
CLAVE = ("NOMBRE DE EQUIPO EN RED", "alarmName", "moi")
_H = Font(name="Arial", bold=True, color="FFFFFF", size=10)
_HF = PatternFill("solid", fgColor="1F3864")
_IN = PatternFill("solid", fgColor="FFF2CC")
_N = Font(name="Arial", size=10)
_B = Border(*(Side(style="thin", color="BFBFBF"),) * 4)


# ------------------------------------------------------------------------------------------------ escritura Excel
def _celda(v):
    """Valor apto para Excel: sin NaN, fechas sin zona horaria (como texto legible), listas como texto."""
    if v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NaT:
        return None
    if isinstance(v, (pd.Timestamp, np.datetime64)) or hasattr(v, "tzinfo"):
        try:
            return pd.Timestamp(v).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return str(v)
    if isinstance(v, (list, tuple, set, np.ndarray)):
        return ", ".join(map(str, v))
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, np.generic):
        return v.item()
    return v


def escribir_planilla(ruta, instrucciones, hojas):
    """hojas: lista de (nombre, DataFrame, columnas_a_llenar: dict{columna: lista_de_valores_o_None})."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Instrucciones"
    for i, linea in enumerate(instrucciones, 1):
        c = ws.cell(i, 1, linea)
        c.font = Font(name="Arial", size=11 if i > 1 else 13, bold=(i == 1))
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 120
    for nombre, df, llenar in hojas:
        ws = wb.create_sheet(nombre[:31])
        cols = list(df.columns) + [c for c in llenar if c not in df.columns]
        ws.append(cols)
        for c in ws[1]:
            c.font, c.fill, c.border = _H, _HF, _B
            c.alignment = Alignment(wrap_text=True, vertical="center")
        for r in df.itertuples(index=False):
            ws.append([_celda(v) for v in r] + [None] * (len(cols) - len(df.columns)))
        n = ws.max_row
        for j, col in enumerate(cols, 1):
            ws.column_dimensions[get_column_letter(j)].width = min(45, max(12, len(str(col)) + 2))
            for i in range(2, n + 1):
                cell = ws.cell(i, j)
                cell.font, cell.border = _N, _B
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                if col in llenar:
                    cell.fill = _IN
            if col in llenar and llenar[col] and n >= 2:
                dv = DataValidation(type="list", formula1='"' + ",".join(llenar[col]) + '"', allow_blank=True)
                ws.add_data_validation(dv)
                dv.add(f"{get_column_letter(j)}2:{get_column_letter(j)}{n}")
        ws.freeze_panes = "B2"
    wb.save(ruta)
    return ruta


def _estratificada(df, col, n, semilla=SEMILLA):
    """Muestra de n filas con asignación proporcional por estrato (mínimo 1 por estrato) y semilla fija."""
    rng = np.random.default_rng(semilla)
    tam = df[col].value_counts()
    cuota = (tam / tam.sum() * n).round().astype(int).clip(lower=1)
    while cuota.sum() > n:
        cuota[cuota.idxmax()] -= 1
    while cuota.sum() < n:
        cuota[cuota.idxmax()] += 1
    partes = []
    for est, k in cuota.items():
        g = df[df[col] == est]
        partes.append(g.iloc[rng.permutation(len(g))[:k]])
    return pd.concat(partes).reset_index(drop=True)


# ------------------------------------------------------------------------------------------------ HE2
def eventos_unicos(dn):
    """dn: salida de marcar_nuevas_por_gestor (columna «nueva»). Cada alarma nueva abre un evento único de su clave
    (equipo, alarmName, moi); las filas siguientes de la misma clave sin «nueva» son repeticiones de ese evento.
    Devuelve una fila por evento con la evidencia para la auditoría."""
    clave = [c for c in CLAVE if c in dn.columns]
    d = dn.sort_values(clave + ["ventana_ts"]).copy()
    d["_k"] = d[clave].astype(str).agg("|".join, axis=1)
    d["_ev"] = d.groupby("_k")["nueva"].cumsum()
    d = d[d["_ev"] > 0]
    occ = "occurUtc" if "occurUtc" in d else None
    agg = {"ventana_ts": ["min", "max", "size"]}
    if occ:
        agg[occ] = ["first", "nunique"]
    e = d.groupby(["_k", "_ev"]).agg(agg)
    e.columns = ["primera_captura", "ultima_captura", "n_registros"] + (["occurUtc_inicial", "n_occurUtc_distintos"] if occ else [])
    e = e.reset_index()
    primeras = d.drop_duplicates(["_k", "_ev"]).set_index(["_k", "_ev"])
    for c in ("segmento_red",) + tuple(clave):
        if c in primeras:
            e[c] = primeras[c].to_numpy()
    if occ:
        e["occurUtc_igual_al_evento_anterior"] = (e.groupby("_k")["occurUtc_inicial"].shift(1) == e["occurUtc_inicial"])
    e["sugerencia_repeticion"] = np.where(e.get("occurUtc_igual_al_evento_anterior", False), "Revisar: misma hora de ocurrencia que el evento anterior de la misma clave", "")
    e["sugerencia_fusion"] = np.where(e.get("n_occurUtc_distintos", 1) > 1, "Revisar: más de una hora de ocurrencia dentro del evento", "")
    return e.drop(columns=["_ev"]).rename(columns={"_k": "clave"})


def filas_concatenacion(df):
    """Concatenación de capturas: cada fila de cada captura, con la evidencia de si su instancia ya aparece antes."""
    clave = [c for c in CLAVE if c in df.columns]
    d = df.sort_values(clave + ["ventana_ts"]).copy()
    d["clave"] = d[clave].astype(str).agg("|".join, axis=1)
    occ = "occurUtc" if "occurUtc" in d else None
    d["n_filas_misma_clave"] = d.groupby("clave")["clave"].transform("size")
    if occ:
        d["ya_aparece_antes_misma_ocurrencia"] = d.duplicated(["clave", occ], keep="first")
    keep = ["segmento_red", "ventana_ts", *clave, *( [occ] if occ else []), "clave", "n_filas_misma_clave"] + \
           (["ya_aparece_antes_misma_ocurrencia"] if occ else [])
    return d[[c for c in keep if c in d.columns]]


def planilla_he2(dn, df, ruta, n=300, semilla=SEMILLA):
    ev = eventos_unicos(dn)
    sal = _estratificada(ev, "segmento_red", n, semilla)
    sal.insert(0, "id_auditoria", [f"S{k + 1:03d}" for k in range(len(sal))])
    con = _estratificada(filas_concatenacion(df), "segmento_red", n, semilla)
    con.insert(0, "id_auditoria", [f"C{k + 1:03d}" for k in range(len(con))])
    sn = ["Sí", "No"]
    instr = ["HE2 · Auditoría de duplicados y fusiones (plan v05, Tabla 38). Ejecuta: Marlon Ingaruca, sin expertos.",
             "Unidad común: la fila de la tabla evaluada. Hoja «Salida»: 300 eventos únicos; hoja «Concatenacion»: 300 filas de "
             "la concatenación de capturas; misma estratificación proporcional por gestor y semilla 42.",
             "Repetición indebida = la fila repite una instancia física ya representada por otra fila de la MISMA tabla.",
             "Fusión errónea (solo en «Salida») = el evento agrupa registros de dos o más instancias distintas.",
             "Las columnas «sugerencia_…» y «ya_aparece_antes…» son ayudas automáticas: la decisión es del auditor, revisando "
             "el gestor y las capturas. Si una fila es ilegible, márquela y se sortea un reemplazo.",
             "Tasas: (a) repeticiones / 300 en cada hoja (umbral ≤ 1 % en la salida); (b) fusiones / 300 en la salida (≤ 1 %).",
             "Archivo INTERNO: puede contener nombres reales; no se versiona ni se comparte."]
    return escribir_planilla(ruta, instr, [
        ("Salida", sal, {"repeticion_indebida": sn, "fusion_erronea": sn, "ilegible": sn, "evidencia_auditor": None}),
        ("Concatenacion", con, {"repeticion_indebida": sn, "ilegible": sn, "evidencia_auditor": None}),
    ])


def tasas_he2(ruta):
    s = pd.read_excel(ruta, sheet_name="Salida")
    c = pd.read_excel(ruta, sheet_name="Concatenacion")
    f = lambda x, col: int((x[col].astype(str).str.strip().str.lower() == "sí").sum())
    return {"salida_repeticiones": f(s, "repeticion_indebida"), "salida_fusiones": f(s, "fusion_erronea"),
            "salida_n": int((s["ilegible"].astype(str).str.lower() != "sí").sum()),
            "concatenacion_repeticiones": f(c, "repeticion_indebida"),
            "concatenacion_n": int((c["ilegible"].astype(str).str.lower() != "sí").sum())}


# ------------------------------------------------------------------------------------------------ HE3
def estrato_he3(r):
    est, tn = str(r.get("estructura", "")), str(r.get("tipo_nodo", "")).lower()
    if est == "anillo":
        return "transporte en anillo"
    if est == "bus":
        return "transporte en bus"
    for t in ("distrital", "intermedio", "terminal"):
        if t in tn:
            return t
    return None


def cuotas_he3(tamanos, n=60):
    """Reparto de n sitios entre estratos: igual por estrato; un estrato con menos sitios que su cuota entra completo
    (censo) y el faltante se reparte en partes iguales entre los demás, empezando por los de más sitios disponibles."""
    tam = dict(tamanos)
    cuota = {e: 0 for e in tam}
    resto = n
    while resto > 0:
        abiertos = [e for e in tam if cuota[e] < tam[e]]
        if not abiertos:
            break
        k = max(1, resto // len(abiertos))
        for e in sorted(abiertos, key=lambda e: (-(tam[e] - cuota[e]), e)):
            if resto == 0:
                break
            x = min(k, tam[e] - cuota[e], resto)
            cuota[e] += x
            resto -= x
    return cuota


def planilla_he3(A, ruta, n=60, reserva=5, semilla=SEMILLA):
    a = A.reset_index().rename(columns={A.index.name or "index": "sitio"})
    a["estrato"] = a.apply(estrato_he3, axis=1)
    a = a[a["estrato"].notna() & a["padre"].notna()]
    rng = np.random.default_rng(semilla)
    estratos = sorted(a["estrato"].unique())
    cuota = cuotas_he3(a["estrato"].value_counts().to_dict(), n)
    filas = []
    for est in estratos:
        g = a[a["estrato"] == est]
        g = g.iloc[rng.permutation(len(g))]
        k = cuota[est]
        for i, (_, r) in enumerate(g.head(k + reserva).iterrows()):
            filas.append({"estrato": est, "orden_sorteo": i + 1, "uso": "muestra" if i < k else "reserva",
                          "sitios_en_estrato": len(g),
                          "sitio": r["sitio"], "padres_segun_grafo": ", ".join(map(str, r.get("padres") or [r["padre"]])),
                          "padre_principal_segun_grafo": r["padre"]})
    m = pd.DataFrame(filas)
    m.insert(0, "dependencia_id", [f"D{x + 1:03d}" for x in range(len(m))])
    reparto = "; ".join(f"{e}: {cuota[e]} de {int((a['estrato'] == e).sum())}" for e in estratos)
    instr = ["HE3 · Verificación de dependencias (plan v05, Tabla 39). Ejecuta: Paul Yaringaño con un experto del NOC.",
             f"Muestra: {sum(cuota.values())} sitios estratificados por estructura y tipo de nodo, semilla 42. Reparto "
             f"(muestra de sitios del estrato): {reparto}. Un estrato con menos sitios que su cuota entra completo y el "
             "faltante se reparte en partes iguales entre los demás.",
             "Las filas «reserva» se usan en orden solo si el experto no puede confirmar una dependencia del mismo estrato.",
             "Para cada sitio, el experto indica de qué sitio(s) depende según el NOC y se clasifica: recuperada (coincide con el "
             "grafo), incorrecta (el grafo afirma una dependencia que el NOC niega) o ausente (el NOC confirma una que el grafo no "
             "tiene). Fuente: conocimiento del NOC y la documentación de la red que el experto consulte (se anota en observaciones).",
             f"Umbral: recuperadas / {sum(cuota.values())} ≥ 95 %. Se informan incorrectas, ausentes y reemplazos.",
             "Archivo INTERNO con códigos reales de sitio: no se versiona ni se comparte."]
    return escribir_planilla(ruta, instr, [("Dependencias", m, {
        "padres_segun_NOC": None, "confirmada_por_experto": ["Sí", "No"],
        "clasificacion": ["recuperada", "incorrecta", "ausente", "incorrecta y ausente"],
        "observaciones": None, "experto_seudonimo": None, "fecha": None})])


# ------------------------------------------------------------------------------------------------ HE1
def catalogo_he1(ruta_ttl):
    t = open(ruta_ttl, encoding="utf-8").read()
    filas = []
    for tipo, patron in (("Clase", r"^:(\w+)\s+a\s+owl:Class"), ("Relación", r"^:(\w+)\s+a\s+owl:ObjectProperty"),
                         ("Atributo", r"^:(\w+)\s+a\s+owl:DatatypeProperty")):
        filas += [{"tipo": tipo, "elemento": x} for x in re.findall(patron, t, re.M)]
    c = pd.DataFrame(filas)
    c.insert(0, "item", [f"I{k + 1:02d}" for k in range(len(c))])
    return c


FICHA_ETIQUETADO = ["Identificación del paquete y de las capturas", "Calidad de captura", "Escenario", "Rol de cada evento",
                    "Mezcla y fragmentación", "Conjunto primario y equipo", "Etiqueta (estado)", "Criterios de confirmación (a), (b) y (c)",
                    "Confianza", "Causa física", "Justificación y disponibilidad", "Tiempo empleado"]
FICHA_TRAZAS = ["Elementos recuperables", "Relaciones existentes", "Secuencia consistente", "Conclusión sustentada",
                "Decisión (verificable / no verificable)"]


def planilla_he1(ruta_ttl, ruta, jueces=("J1", "J2", "J3")):
    cat = catalogo_he1(ruta_ttl)
    esc = ["1", "2", "3", "4"]
    filas = ([{"instrumento": "Esquema (HE1)", "item": f"{r.item} · {r.tipo}: {r.elemento}"} for r in cat.itertuples()] +
             [{"instrumento": "Ficha de etiquetado", "item": f"E{k + 1:02d} · {x}"} for k, x in enumerate(FICHA_ETIQUETADO)] +
             [{"instrumento": "Ficha de trazas", "item": f"T{k + 1:02d} · {x}"} for k, x in enumerate(FICHA_TRAZAS)])
    base = pd.DataFrame(filas)
    llenar = {}
    for j in jueces:
        llenar[f"{j}_pertinencia"] = esc
        llenar[f"{j}_claridad"] = esc
        llenar[f"{j}_observacion"] = None
    cobertura = pd.DataFrame({"n": [f"C{k + 1:02d}" for k in range(30)], "concepto_del_NOC": [None] * 30})
    instr = ["HE1 · Validación de contenido (V de Aiken) y cobertura del esquema (plan v05, Tabla 37). Ejecuta: Christian "
             "Gutierrez con tres expertos (J1, J2, J3, seudónimos).",
             "Hoja «Validacion»: cada juez califica cada ítem en pertinencia y claridad (1 = no cumple; 2 = nivel bajo; "
             "3 = nivel moderado; 4 = nivel alto). V = S / [n (c − 1)], con n = 3 y c = 4; criterio V ≥ 0,80 por ítem.",
             "Hoja «Cobertura»: los expertos listan los conceptos y relaciones que usan en el NOC para diagnosticar (catálogo de "
             "referencia) y se marca si el esquema los cubre. Cobertura = cubiertos / total; umbral ≥ 90 %.",
             "Si un ítem de la ficha de etiquetado (ya usada en el piloto y el lote 1) debe cambiar, se registra como guía v1.2 "
             "y se aplica solo a las tandas aún no etiquetadas."]
    return escribir_planilla(ruta, instr, [("Validacion", base, llenar),
                                           ("Cobertura", cobertura, {"concepto_del_NOC": None, "cubierto_por_el_esquema": ["Sí", "No"],
                                                                     "elemento_del_esquema": None, "observacion": None}),
                                           ("Esquema", cat, {})])


def v_aiken(ruta, jueces=("J1", "J2", "J3"), c=4):
    d = pd.read_excel(ruta, sheet_name="Validacion")
    out = d[["instrumento", "item"]].copy()
    for crit in ("pertinencia", "claridad"):
        x = d[[f"{j}_{crit}" for j in jueces]].apply(pd.to_numeric, errors="coerce")
        out[f"V_{crit}"] = ((x - 1).sum(axis=1) / (x.notna().sum(axis=1) * (c - 1))).round(3)
    out["cumple"] = (out[["V_pertinencia", "V_claridad"]].min(axis=1) >= 0.80).map({True: "Sí", False: "Corregir"})
    return out


# ------------------------------------------------------------------------------------------------ HE5
def planilla_he5(modelo, df_te, verdad_conf, ruta, max_n=30, semilla=SEMILLA, col_clase="clase"):
    v = verdad_conf.copy()
    if len(v) > max_n:
        v = _estratificada(v, col_clase, max_n, semilla)
    filas = []
    presentes = set(df_te["incidente_id"])
    for r in v.itertuples():
        if r.incidente_id not in presentes:
            filas.append({"paquete_id": r.paquete_id, "escenario": getattr(r, col_clase, ""),
                          "traza_T3+": "(episodio sin candidatas en la prueba reconstruida: revisar)"})
            continue
        ex = modelo.explicar(df_te, r.incidente_id, top=3)
        traza = " | ".join(f"{int(x['rank'])}. {x['alarma']} @ {x['equipo']} (puntaje {x['score']}, espontánea "
                           f"{x['p_espontanea']}, explica {x['alarmas_que_explica']}: {x['explica_directamente']})"
                           for _, x in ex.iterrows())
        filas.append({"paquete_id": r.paquete_id, "escenario": getattr(r, col_clase, ""), "traza_T3+": traza})
    t = pd.DataFrame(filas)
    sn = ["Sí", "No"]
    instr = ["HE5 · Verificación de trazas (plan v05, Tabla 40). Ejecuta: Christian Gutierrez con dos expertos.",
             f"Se evalúan todas las trazas de los episodios confirmados si son {max_n} o menos; si no, una muestra de {max_n} "
             "estratificada por escenario (semilla 42).",
             "Para cada traza, responda los cuatro criterios. Verificable si los cuatro son «Sí». Las abstenciones no se califican "
             "con los criterios: se verifica que su motivo sea correcto.",
             "Umbral: trazas verificables / trazas evaluadas ≥ 80 %. Archivo INTERNO: no se versiona ni se comparte."]
    return escribir_planilla(ruta, instr, [("Trazas", t, {
        "elementos_recuperables": sn, "relaciones_existentes": sn, "secuencia_consistente": sn,
        "conclusion_sustentada": sn, "decision": ["Verificable", "No verificable", "Abstención: motivo correcto",
                                                   "Abstención: motivo incorrecto"],
        "motivo": None, "experto_seudonimo": None, "tiempo_min": None})])
