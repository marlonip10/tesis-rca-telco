import nbformat as nbf

nb = nbf.v4.new_notebook()
C = []
md = lambda s: C.append(nbf.v4.new_markdown_cell(s))
code = lambda s: C.append(nbf.v4.new_code_cell(s))

md("""# Evaluación en la prueba · lote 1 (preliminar) y análisis intermedio con el lote 2

**Tesis:** Identificación de alarmas primarias en una red de telecomunicaciones mediante grafos heterogéneos e inferencia.

Entrena cada método **solo con desarrollo** (protocolo congelado el 16-dic-2026) y los evalúa en los episodios de prueba
contra el conjunto primario adjudicado por los expertos.

**Dos usos, un mismo cuaderno** (sección 1, `TANDAS` y `FIN_DATOS`):
- **Lote 1 (preliminar):** `TANDAS = ["prueba"]`, `FIN_DATOS = 10-dic`. Reproduce el resultado del 18-dic y agrega el
  motor temporal (HE4), la familia confirmatoria del plan (HE6 y HE4 con Holm), el IC por conglomerados y el análisis de
  errores.
- **Análisis intermedio (lote 1 + tandas del lote 2):** agregar las tandas cuya verdad esté cerrada (p. ej.
  `"prueba_L2a"`) y poner `FIN_DATOS` en el último día de la última tanda. Es **descriptivo**: el contraste
  confirmatorio de las hipótesis se hace al cerrar la prueba (3-feb-2027).

**Contenido** 1. Configuración · 2. Cierre de la verdad · 3. Datos · 4. Verdad por episodio · 5. Rankings ·
6. Resultados · 7. Familia confirmatoria (HE6, HE4) · 8. Comparaciones exploratorias · 9. Subgrupos ·
10. Análisis de errores · 11. Archivos de salida ·
12. Datos para el levantamiento de observaciones (plan v04) · 13. Instrumentos de verificación ·
14. Trazas para la interfaz con LLM · 15. Análisis secundario v0.4 (solo lote 2)

**Privacidad.** En `results/prueba/` solo quedan métricas agregadas (se versionan). El detalle por paquete y el
análisis de errores, con códigos T001/T001-005 y sin nombres de equipos, quedan en `reports/prueba/` (no se versionan).""")

md("## 1. Configuración y estado del protocolo")
code("""import sys, json, datetime
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path.cwd()
if not (ROOT / "src").exists() and (ROOT.parent / "src").exists():
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from src.ingesta import cargar_dataset, completitud_capturas
from src.grafo import construir_grafo, grafo_sitios, jerarquia_sitios, arbol_dependencia
from src.conectividad import cargar_conectividad, eventos_conectividad
from src.etiquetado import detectar_desfase_horas
from src.episodios import construir_episodios, candidatos, estado_protocolo
from src.piloto import verdad_desde_adjudicacion
from src.evaluacion import (rankear, evaluar_conjunto, intervalo_bootstrap, intervalo_bootstrap_diferencia, mcnemar,
                            holm, por_subgrupo)
from src.motor import HawkesTopologico, TIPOS_PERDIDA_GESTION
from src.tracking import huella_archivo

BASE_DIR = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"
PRUEBA = ROOT / "reports" / "prueba"                                   # no se versiona
INTERIM = ROOT / "data" / "interim"

# ---------------------------------------------------------------- QUÉ SE EVALÚA (editar aquí)
# Tandas con la verdad adjudicada y cerrada. "prueba" = lote 1 (reserva, T001-T055).
# Lote 2: agregar "prueba_L2a", "prueba_L2b", … solo cuando su adjudicación final esté lista.
TANDAS = ["prueba"]
# Último día de capturas que entra: 10-dic para el lote 1; para el análisis intermedio, el FIN_TANDA de la última tanda.
FIN_DATOS = pd.Timestamp("2026-12-10 23:59:59")
# -----------------------------------------------------------------------------------------------

ETIQUETA = "lote1" if TANDAS == ["prueba"] else "intermedio_" + "_".join(t.replace("prueba_", "") for t in TANDAS[1:])
RES_T = ROOT / "results" / "prueba" / ("" if ETIQUETA == "lote1" else ETIQUETA)
RES_T.mkdir(parents=True, exist_ok=True)                               # solo agregados
def adj_de(t):     return PRUEBA / f"adjudicacion_{t}_final.xlsx"
def mapa_de(t):    return INTERIM / f"PRIVADO_{t}_eventos.parquet"
def sel_de(t):     return INTERIM / f"PRIVADO_{t}_seleccion.csv"
def verdad_de(t):  return ROOT / "config" / ("verdad_prueba.json" if t == "prueba" else f"verdad_{t}.json")
def planilla_de(t): return PRUEBA / f"{t}_TODOS_seudonimizada.xlsx"

estado = estado_protocolo(str(ROOT))
print("Protocolo:", estado)
assert estado.get("congelado"), "El protocolo no está congelado: la reserva sigue bloqueada."
if not estado.get("codigo_sin_cambios"):
    print("⚠ El código src/ cambió desde el congelamiento: explicar el cambio en el Anexo E antes de usar estos resultados.")
congelado = json.load(open(ROOT / "config" / "protocolo_congelado.json"))
P = congelado["parametros"]
HP_BASE = dict(tau=float(P.get("tau", 30.0)), gamma=float(P.get("gamma", 0.7)), max_saltos=int(P.get("max_saltos", 8)),
               direccional=bool(P.get("direccional", True)))
USAR_T3_MAS = bool(P.get("tipos_consecuencia"))
PEN = float(P["penalizacion"]) if P.get("penalizacion") is not None else 0.1
METODO_PRINCIPAL = "T3+ · Hawkes con pérdida de gestión como consecuencia" if USAR_T3_MAS else "T3 · Hawkes topológico"
LINEA_BASE = "Línea base (severidad, luego hora)"
MOTOR_TEMPORAL = "MT · motor temporal (sin topología)"
print("Análisis:", ETIQUETA, "| tandas:", TANDAS, "| datos hasta:", FIN_DATOS)
print("Hiperparámetros congelados:", HP_BASE, "| T3+:", USAR_T3_MAS, "| penalización:", PEN)
print("Método principal preregistrado:", METODO_PRINCIPAL)""")
md("""> **Qué muestra.** Qué tandas se evalúan, hasta qué día entran datos y con qué parámetros congelados. Si solo está
> `"prueba"`, es el resultado **preliminar del lote 1**; con tandas del lote 2 es el **análisis intermedio**
> (descriptivo).""")

md("""## 2. Cierre de la verdad

Por cada tanda: la primera vez guarda la huella de su adjudicación final en `config/verdad_*.json` (**hacer commit**);
las siguientes comprueba que no cambió. Si alguien edita una planilla después de ver resultados, el cuaderno se detiene.""")
code("""def _ids(s):
    return [e.strip() for e in str(s if isinstance(s, str) else "").split(",") if e.strip() and e.strip() != "nan"]

adjs, mapas, sels, huellas = [], [], [], {}
for t in TANDAS:
    adj = pd.read_excel(adj_de(t), sheet_name="Adjudicacion", dtype=str)
    mapa = pd.read_parquet(mapa_de(t))
    sel = pd.read_csv(sel_de(t), dtype=str)
    validos = set(mapa["evento_id"])
    problemas = []
    for _, r in adj.iterrows():
        L = _ids(r["primarias_final"])
        if not isinstance(r["estado_final"], str) or not r["estado_final"].strip():
            problemas.append((r["paquete_id"], "estado_final vacío"))
        if [e for e in L if e not in validos or not e.startswith(r["paquete_id"] + "-")]:
            problemas.append((r["paquete_id"], "evento_id que no existe o de otro paquete"))
        if r["estado_final"] in ("confirmada y observable", "probable") and not L:
            problemas.append((r["paquete_id"], f"{r['estado_final']} sin primarias"))
        if r["estado_final"] == "sin alarmas observadas" and L:
            problemas.append((r["paquete_id"], "sin alarmas observadas pero con primarias"))
    if problemas:
        display(pd.DataFrame(problemas, columns=["paquete_id", "problema"]))
        raise ValueError(f"Corrija la adjudicación de {t} antes de cerrar la verdad.")
    huella = huella_archivo(adj_de(t), n=16)
    vj = verdad_de(t)
    if vj.exists():
        previa = json.load(open(vj))
        if previa["huella"] != huella:
            raise RuntimeError(f"La verdad de {t} CAMBIÓ desde su cierre ({previa['fecha_cierre']}).")
        print(f"{t}: verdad cerrada el {previa['fecha_cierre']} · huella {huella} · sin cambios")
    else:
        reg = {"fecha_cierre": datetime.datetime.now().isoformat(timespec="seconds"),
               "archivo": str(adj_de(t).relative_to(ROOT)), "huella": huella, "paquetes": int(len(adj)),
               "estados": adj["estado_final"].value_counts().to_dict(), "decidio": adj["decidio"].value_counts().to_dict(),
               "nota": "Verdad cerrada ANTES de correr cualquier método sobre estos episodios."}
        json.dump(reg, open(vj, "w"), indent=2, ensure_ascii=False)
        print(f"{t}: verdad CERRADA ahora · huella {huella} → haga commit de {vj.relative_to(ROOT)}")
    huellas[t] = huella
    adjs.append(adj.assign(tanda=t)); mapas.append(mapa.assign(tanda=t)); sels.append(sel.assign(tanda=t))
adj = pd.concat(adjs, ignore_index=True)
mapa_t = pd.concat(mapas, ignore_index=True)
sel_t = pd.concat(sels, ignore_index=True)
display(adj.groupby(["tanda", "estado_final"]).size().unstack(fill_value=0))""")

md("## 3. Datos de desarrollo (entrenamiento) y de prueba")
code("""G = construir_grafo(str(BASE_DIR / "red.xlsx"), verbose=False)
J = jerarquia_sitios(G, grafo_sitios(G))
A = arbol_dependencia(G)
comp = completitud_capturas(str(BASE_DIR))

# Desarrollo: igual que el cuaderno 07 (la reserva no entra)
df = cargar_dataset(str(BASE_DIR), str(PROC))
desfase = detectar_desfase_horas(df)
ev = eventos_conectividad(cargar_conectividad(str(BASE_DIR), str(PROC)), desfase_h=desfase)
df_epi, episodios = construir_episodios(df, G, ev_conect=ev, A=A, capturas=comp, completitud=comp, desfase_h=desfase)
df_dev = candidatos(df_epi)

# Prueba: mismas reglas, solo con las capturas hasta FIN_DATOS
df_t = cargar_dataset(str(BASE_DIR), str(PROC), incluir_reserva=True)
tabla_t = cargar_conectividad(str(BASE_DIR), str(PROC), incluir_reserva=True)
posteriores = int((df_t["ventana_ts"] > FIN_DATOS).sum())
df_t = df_t[df_t["ventana_ts"] <= FIN_DATOS]
tabla_t = tabla_t[tabla_t["ventana_ts"] <= FIN_DATOS]
comp_t = comp[comp["ventana_ts"] <= FIN_DATOS]
ev_t = eventos_conectividad(tabla_t, desfase_h=desfase)
df_epi_t, episodios_t = construir_episodios(df_t, G, ev_conect=ev_t, A=A, capturas=comp_t, completitud=comp_t,
                                            desfase_h=desfase, incluir_reserva=True)

ids_prueba = set(sel_t["episodio_id"])
reserva_hoy = set(episodios_t.loc[episodios_t["periodo"] == "reserva", "episodio_id"])
print(f"Desarrollo: {df_epi['episodio_id'].nunique()} episodios · {len(df_dev):,} filas candidatas")
print(f"Filas de alarmas posteriores a {FIN_DATOS:%d-%m-%Y} (no se usan): {posteriores:,}")
print(f"Episodios de prueba reconstruidos: {len(reserva_hoy)} · entregados a los expertos: {len(ids_prueba)}")
faltan, sobran = ids_prueba - reserva_hoy, reserva_hoy - ids_prueba
if faltan or sobran:
    print("⚠ La reconstrucción NO coincide con lo entregado. Faltan:", sorted(faltan)[:10], "· Sobran:", sorted(sobran)[:10])
    raise RuntimeError("Revise FIN_DATOS (debe ser el último día de la última tanda incluida) y que el código sea el "
                       "congelado. No se evalúa sobre episodios distintos de los etiquetados.")
print("✓ Se reproducen exactamente los episodios entregados a los expertos.")
df_te = candidatos(df_epi_t)
df_te = df_te[df_te["incidente_id"].isin(ids_prueba)]""")
md("""> **Qué muestra.** El tamaño del entrenamiento (todo desarrollo, sin etiquetas) y la comprobación clave: los episodios
> de prueba que se reconstruyen ahora son **exactamente** los que recibieron los expertos en las tandas incluidas.""")

md("## 4. Verdad por episodio")
code("""verdad_all = pd.concat([verdad_desde_adjudicacion(str(adj_de(t)), mapa=mapa_t[mapa_t["tanda"] == t]).assign(tanda=t)
                        for t in TANDAS], ignore_index=True)
extra = adj[["paquete_id", "decidio"]].merge(sel_t[["paquete_id", "clase", "asignado"]], on="paquete_id", how="left")
verdad_all = verdad_all.merge(extra, on="paquete_id", how="left")
info_ep = episodios_t.set_index("episodio_id")
verdad_all["tipo"] = verdad_all["incidente_id"].map(info_ep["tipo"])
verdad_all["tras_hueco"] = verdad_all["incidente_id"].map(info_ep["tras_hueco"]).map({True: "tras hueco", False: "normal"})
verdad_all["doble"] = np.where(verdad_all["asignado"] == "AB", "dos expertos", "un experto")
verdad_all["lote"] = np.where(verdad_all["tanda"] == "prueba", "lote 1", "lote 2")

pares = df_te.assign(_p=list(zip(df_te["NOMBRE DE EQUIPO EN RED"].astype(str).str.strip(),
                                 df_te["alarmName"].astype(str).str.strip()))).groupby("incidente_id")["_p"].agg(set)
verdad_all["alcanzable"] = [bool(c & pares.get(i, set())) for c, i in zip(verdad_all["conjunto"], verdad_all["incidente_id"])]

CONJ = {"principal · confirmadas": ["confirmada y observable"],
        "sensibilidad · confirmadas + probables": ["confirmada y observable", "probable"]}
verdades = {k: verdad_all[verdad_all["estado"].isin(v) & verdad_all["conjunto"].map(len).gt(0)] for k, v in CONJ.items()}
resumen_v = pd.DataFrame({k: {"episodios": len(v), "lote 1": int((v["lote"] == "lote 1").sum()),
                              "lote 2": int((v["lote"] == "lote 2").sum()), "primaria alcanzable": int(v["alcanzable"].sum()),
                              "masivos": int((v["clase"] == "masivo").sum()), "puntuales": int((v["clase"] == "puntual").sum()),
                              "de dos expertos": int((v["asignado"] == "AB").sum())} for k, v in verdades.items()}).T
display(resumen_v)""")

md("""### 4.1 Conglomerados de episodios dependientes

El plan (sección 4.4) define como **dependientes** dos episodios que comparten un equipo primario en un intervalo de 24 h.
Los dependientes forman un conglomerado y el bootstrap remuestrea conglomerados enteros, no episodios sueltos.""")
code("""def conglomerados(v, horas=24):
    \"\"\"Une (union-find) los episodios que comparten un equipo primario a 24 h o menos. Devuelve Serie incidente_id → id.\"\"\"
    v = v.reset_index(drop=True)
    padre = list(range(len(v)))
    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]; i = padre[i]
        return i
    t = pd.to_datetime(v["incidente_id"].map(info_ep["ventana_ts"]))
    eqs = [{e for e, _ in c} for c in v["conjunto"]]
    for i in range(len(v)):
        for j in range(i + 1, len(v)):
            if eqs[i] & eqs[j] and abs((t[i] - t[j]).total_seconds()) <= horas * 3600:
                padre[raiz(i)] = raiz(j)
    return pd.Series([raiz(i) for i in range(len(v))], index=v["incidente_id"])

def ic_conglomerados(det_a, clus, det_b=None, n=1000, semilla=42, nivel=0.95):
    \"\"\"IC bootstrap por conglomerados del Top-1 de A, o de la diferencia A − B si se da det_b.\"\"\"
    m = det_a[["incidente_id", "pos"]].rename(columns={"pos": "a"})
    if det_b is not None:
        m = m.merge(det_b[["incidente_id", "pos"]].rename(columns={"pos": "b"}), on="incidente_id")
    m["x"] = (m["a"] == 1).astype(float) - ((m["b"] == 1).astype(float) if det_b is not None else 0.0)
    m["c"] = m["incidente_id"].map(clus)
    g = m.groupby("c")["x"].agg(["sum", "size"])
    rng = np.random.default_rng(semilla)
    idx = rng.integers(0, len(g), size=(n, len(g)))
    s, k = g["sum"].to_numpy()[idx].sum(axis=1), g["size"].to_numpy()[idx].sum(axis=1)
    a = (1 - nivel) / 2
    return round(float(m["x"].mean()), 3), round(float(np.quantile(s / k, a)), 3), round(float(np.quantile(s / k, 1 - a)), 3)

clusters = {k: conglomerados(v) for k, v in verdades.items()}
for k, cl in clusters.items():
    print(f"{k}: {len(cl)} episodios en {cl.nunique()} conglomerados (el mayor con {cl.value_counts().max()} episodios)")""")

md("## 5. Entrenamiento (solo desarrollo) y rankings en la prueba")
code("""cons = dict(tipos_consecuencia=TIPOS_PERDIDA_GESTION, penalizacion=PEN) if USAR_T3_MAS else {}
m_t3 = HawkesTopologico(G, J=J, **HP_BASE).fit(df_dev)
m_t3p = HawkesTopologico(G, J=J, **HP_BASE, tipos_consecuencia=TIPOS_PERDIDA_GESTION, penalizacion=PEN).fit(df_dev)
# Motor temporal (HE4): el MISMO motor que el principal, sin señales topológicas. Solo cambian parámetros:
# sin máscara de saltos (max_saltos=None), sin atenuación por salto (γ = 1) y sin dirección aguas abajo.
HP_MT = dict(HP_BASE, gamma=1.0, max_saltos=None, direccional=False)
m_mt = HawkesTopologico(G, J=J, **HP_MT, **cons).fit(df_dev)
for nom, m in (("T3", m_t3), ("T3+", m_t3p), ("MT", m_mt)):
    print(f"EM · {nom}: {len(m.historial)} iteraciones, β = {m.beta:.4f} s⁻¹")
rankings = {
    "T3+ · Hawkes con pérdida de gestión como consecuencia": m_t3p.rankear(df_te, nivel="alarma"),
    "T3 · Hawkes topológico": m_t3.rankear(df_te, nivel="alarma"),
    MOTOR_TEMPORAL: m_mt.rankear(df_te, nivel="alarma"),
    LINEA_BASE: rankear(df_te, "severidad", nivel="alarma"),
    "T1 · topológico": rankear(df_te, "topologico", G=G, nivel="alarma"),
    "T0 · temporal": rankear(df_te, "temporal", nivel="alarma"),
}""")
md("""> **Qué muestra.** Las iteraciones del EM y la rapidez estimada (β) de cada motor. El motor temporal usa los mismos
> datos, tipos de consecuencia y parámetros temporales que el principal; solo pierde la topología (máscara, atenuación y
> dirección). Es la comparación que pide la HE4.""")

md("## 6. Resultados")
code("""tablas, detalles = {}, {}
for nombre_v, v in verdades.items():
    filas = []
    for metodo, rk in rankings.items():
        res, det = evaluar_conjunto(rk, v)
        lo, hi = intervalo_bootstrap(det, k=1)
        _, clo, chi = ic_conglomerados(det, clusters[nombre_v])
        filas.append({"metodo": metodo, **res, "top_1_ic95": f"[{lo:.2f}, {hi:.2f}]",
                      "top_1_ic95_conglomerados": f"[{clo:.2f}, {chi:.2f}]"})
        detalles[(nombre_v, metodo)] = det
    tablas[nombre_v] = pd.DataFrame(filas).set_index("metodo")
    print(f"\\n=== {nombre_v} ({len(v)} episodios)")
    display(tablas[nombre_v][["top_1_alarma", "top_1_ic95", "top_1_ic95_conglomerados", "top_1_equipo", "top_3_alarma",
                              "mrr_alarma", "equipos_revisados", "abstencion"]])""")
md("""> **Qué muestra la tabla.** Para cada método: Top-1 por conjunto primario con dos intervalos al 95 % (por episodio,
> como el 18-dic, y por conglomerados, como pide el plan), Top-1 por equipo, Top-3, MRR y equipos revisados.""")

md("""## 7. Familia confirmatoria del plan: HE6 y HE4

El plan fija una sola familia confirmatoria con ajuste de Holm: **HE6** (método principal frente a la línea base) y
**HE4** (método principal frente al motor temporal). En el lote 1 y en el análisis intermedio el resultado es
**preliminar/descriptivo**; el contraste que decide las hipótesis se hace al cerrar la prueba.""")
code("""FAMILIA = {"HE6": LINEA_BASE, "HE4": MOTOR_TEMPORAL}
confirmatoria = {}
for nombre_v in verdades:
    dp = detalles[(nombre_v, METODO_PRINCIPAL)]
    filas, pv = [], {}
    for h, metodo in FAMILIA.items():
        do = detalles[(nombre_v, metodo)]
        b, c, p = mcnemar(dp, do)
        d, lo, hi = intervalo_bootstrap_diferencia(dp, do)
        _, clo, chi = ic_conglomerados(dp, clusters[nombre_v], det_b=do)
        pv[h] = p
        filas.append({"hipotesis": h, "frente_a": metodo, "solo_acierta_principal": b, "solo_acierta_otro": c,
                      "diferencia_top1": d, "dif_ic95_episodios": f"[{lo:+.2f}, {hi:+.2f}]",
                      "dif_ic95_conglomerados": f"[{clo:+.2f}, {chi:+.2f}]", "p_mcnemar": p})
    t = pd.DataFrame(filas).set_index("hipotesis")
    t["p_holm"] = pd.Series(holm(pv))
    umbral = float(P.get("umbral_HE6_pp", 15)) / 100
    lo_c = float(t.loc["HE6", "dif_ic95_conglomerados"].strip("[]").split(",")[0])
    t["criterio"] = ""
    t.loc["HE6", "criterio"] = ("cumple" if (t.loc["HE6", "diferencia_top1"] >= umbral and lo_c > 0 and
                                             t.loc["HE6", "p_holm"] < 0.05) else "no cumple")
    t.loc["HE4", "criterio"] = ("cumple" if (t.loc["HE4", "diferencia_top1"] > 0 and t.loc["HE4", "p_holm"] < 0.05)
                                else "no cumple")
    confirmatoria[nombre_v] = t
    print(f"\\n=== {METODO_PRINCIPAL} · familia confirmatoria · {nombre_v}")
    display(t)""")
md("""> **Qué muestra.** Para HE6 y HE4: aciertos exclusivos de cada método, diferencia de Top-1 con su IC (por episodio y
> por conglomerados), p de McNemar exacto y p ajustado por Holm sobre las dos hipótesis. HE6 «cumple» solo si la
> diferencia es ≥ 15 puntos, el límite inferior del IC por conglomerados es > 0 y p ajustado < 0,05. Con pocos episodios
> lo esperable es «no cumple»: se informa igual.""")

md("""## 8. Comparaciones exploratorias

Las demás comparaciones (T3, T1 y T0) no son hipótesis del plan: se informan para interpretar, con su p sin ajustar y
un ajuste de Holm solo entre ellas.""")
code("""exploratorias = {}
for nombre_v in verdades:
    dp = detalles[(nombre_v, METODO_PRINCIPAL)]
    filas, pv = [], {}
    for metodo in rankings:
        if metodo in (METODO_PRINCIPAL, *FAMILIA.values()):
            continue
        b, c, p = mcnemar(dp, detalles[(nombre_v, metodo)])
        d, lo, hi = intervalo_bootstrap_diferencia(dp, detalles[(nombre_v, metodo)])
        pv[metodo] = p
        filas.append({"frente_a": metodo, "solo_acierta_principal": b, "solo_acierta_otro": c, "p_mcnemar": p,
                      "diferencia_top1": d, "dif_ic95": f"[{lo:+.2f}, {hi:+.2f}]"})
    t = pd.DataFrame(filas).set_index("frente_a")
    t["p_holm_exploratorio"] = pd.Series(holm(pv))
    exploratorias[nombre_v] = t
    print(f"\\n=== {METODO_PRINCIPAL} frente a otras referencias · {nombre_v}")
    display(t)""")

md("## 9. Subgrupos (análisis de sensibilidad)")
code("""nombre_v = "sensibilidad · confirmadas + probables"
cols = ["clase", "tipo", "tras_hueco", "doble", "estado", "lote"]
for col in cols:
    partes = []
    for metodo in (METODO_PRINCIPAL, LINEA_BASE, MOTOR_TEMPORAL):
        det = detalles[(nombre_v, metodo)].drop(columns=[c for c in cols if c in detalles[(nombre_v, metodo)]],
                                                errors="ignore")
        det = det.merge(verdades[nombre_v][["incidente_id"] + cols], on="incidente_id", how="left")
        partes.append(por_subgrupo(det, col).assign(metodo=metodo))
    print(f"\\n— por {col}")
    display(pd.concat(partes).pivot(index=col, columns="metodo", values=["episodios", "top_1_alarma"]))""")
md("""> **Qué muestra.** El Top-1 del método principal, de la línea base y del motor temporal por tipo de episodio. Con
> grupos pequeños solo sirve para ver tendencias.""")

md("""## 10. Análisis de errores del método principal

Episodio por episodio, **dónde y por qué** falla el método principal (análisis principal: confirmadas). La planilla
`reports/prueba/analisis_errores_<ETIQUETA>.xlsx` usa solo códigos de evento (T001-005) y nombres de alarma: se puede
compartir para clasificar los errores. La columna `patron` es una primera clasificación automática que el equipo revisa.""")
code("""horas = []
for t in TANDAS:
    if planilla_de(t).exists():
        a = pd.read_excel(planilla_de(t), sheet_name="Alarmas", dtype={"paquete_id": str, "evento_id": str})
        horas.append(a[["evento_id", "hora_evento_(local)", "origen", "en_cabecera", "equipo", "rol_equipo"]])
horas = pd.concat(horas, ignore_index=True).set_index("evento_id") if horas else pd.DataFrame()
m_ev = mapa_t.assign(_par=list(zip(mapa_t["equipo"].astype(str).str.strip(), mapa_t["alarma"].astype(str).str.strip())))

def eventos_de(pid, par):
    return list(m_ev.loc[(m_ev["paquete_id"] == pid) & (m_ev["_par"] == par), "evento_id"])

nombre_v = "principal · confirmadas"
v = verdades[nombre_v].set_index("incidente_id")
rk = rankings[METODO_PRINCIPAL]
filas = []
for _, d in detalles[(nombre_v, METODO_PRINCIPAL)].iterrows():
    iid = d["incidente_id"]
    if d["pos"] == 1:
        continue
    pid = v.at[iid, "paquete_id"]
    top = rk[(rk["incidente_id"] == iid) & (rk["rank"] == 1)]
    par = (str(top["equipo"].iloc[0]).strip(), str(top["alarma"].iloc[0]).strip()) if len(top) else (None, None)
    ev_top = eventos_de(pid, par)
    prim = _ids(adj.set_index("paquete_id").at[pid, "primarias_final"])
    h = lambda e: pd.to_datetime(horas["hora_evento_(local)"].get(e), errors="coerce") if len(horas) else pd.NaT
    t_top = min([h(e) for e in ev_top if pd.notna(h(e))], default=pd.NaT)
    t_pri = min([h(e) for e in prim if pd.notna(h(e))], default=pd.NaT)
    dt = (t_top - t_pri).total_seconds() if pd.notna(t_top) and pd.notna(t_pri) else np.nan
    origen = horas["origen"].get(ev_top[0]) if ev_top and len(horas) else None
    mismo_eq = bool(ev_top) and len(horas) and horas["equipo"].get(ev_top[0]) in {horas["equipo"].get(e) for e in prim}
    if par[1] in TIPOS_PERDIDA_GESTION:
        patron = "propone una pérdida de gestión"
    elif origen in ("persistente", "cronica"):
        patron = "propone una alarma persistente"
    elif mismo_eq:
        patron = "mismo equipo que la primaria (otra alarma)"
    elif pd.notna(dt) and dt < 0:
        patron = "propone una alarma anterior a la primaria (¿relojes?)"
    elif pd.notna(dt) and dt > 0:
        patron = "propone una consecuencia posterior"
    else:
        patron = "revisar"
    fila = {"paquete_id": pid, "tanda": v.at[iid, "tanda"], "clase": v.at[iid, "clase"], "tipo": v.at[iid, "tipo"],
            "tras_hueco": v.at[iid, "tras_hueco"], "propuesta_T3+": ", ".join(ev_top), "alarma_propuesta": par[1],
            "origen_propuesta": origen, "primarias_adjudicadas": ", ".join(prim), "dif_s_propuesta_menos_primaria": dt,
            "patron": patron}
    for metodo in rankings:
        corto = {LINEA_BASE: "LB", MOTOR_TEMPORAL: "MT"}.get(metodo, metodo.split(" ·")[0])
        dm = detalles[(nombre_v, metodo)].set_index("incidente_id")
        fila[f"pos_{corto}"] = dm.at[iid, "pos"]
    filas.append(fila)
errores = pd.DataFrame(filas).sort_values("paquete_id") if filas else pd.DataFrame()
print(f"Fallos de Top-1 del método principal: {len(errores)} de {len(v)} episodios confirmados")
if len(errores):
    display(errores["patron"].value_counts().rename("episodios").to_frame())
    display(errores)
    errores.to_excel(PRUEBA / f"analisis_errores_{ETIQUETA}.xlsx", index=False)""")
md("""> **Qué muestra.** Cada fallo del método principal con la alarma que propuso en primer lugar, la primaria adjudicada,
> la diferencia de tiempo entre ambas, la posición en que cada método puso la primaria y un patrón preliminar. Sirve para
> la discusión de la tesis (sección 3.4) y para el simulacro: explicar los errores es tan importante como el acierto.""")

md("## 11. Archivos de salida")
code("""for nombre_v, t in tablas.items():
    sufijo = "principal" if nombre_v.startswith("principal") else "sensibilidad"
    t.to_csv(RES_T / f"metricas_{sufijo}.csv")
    confirmatoria[nombre_v].to_csv(RES_T / f"confirmatoria_{sufijo}.csv")
    exploratorias[nombre_v].to_csv(RES_T / f"comparaciones_{sufijo}.csv")
json.dump({"fecha": datetime.datetime.now().isoformat(timespec="seconds"), "analisis": ETIQUETA, "tandas": TANDAS,
           "fin_datos": str(FIN_DATOS), "huellas_verdad": huellas, "metodo_principal": METODO_PRINCIPAL,
           "hiperparametros": HP_BASE, "motor_temporal": {k: v for k, v in HP_MT.items()}, "penalizacion_T3mas": PEN,
           "episodios": {k: len(v) for k, v in verdades.items()},
           "conglomerados": {k: int(c.nunique()) for k, c in clusters.items()},
           "top_1_alarma": {k: t["top_1_alarma"].to_dict() for k, t in tablas.items()},
           "familia_confirmatoria": {k: t[["diferencia_top1", "p_mcnemar", "p_holm", "criterio"]].to_dict()
                                     for k, t in confirmatoria.items()},
           "fallos_principal": int(len(errores)), "estado_protocolo": estado},
          open(RES_T / "resumen_prueba.json", "w"), indent=2, ensure_ascii=False, default=str)

det_pq = verdad_all[["paquete_id", "tanda", "incidente_id", "estado", "clase", "tipo", "tras_hueco", "doble",
                     "alcanzable"]].copy()
for metodo in rankings:
    d = detalles[("sensibilidad · confirmadas + probables", metodo)][["incidente_id", "pos", "pos_equipo"]]
    corto = {LINEA_BASE: "LB", MOTOR_TEMPORAL: "MT"}.get(metodo, metodo.split(" ·")[0])
    det_pq = det_pq.merge(d.rename(columns={"pos": f"pos_{corto}", "pos_equipo": f"pos_equipo_{corto}"}),
                          on="incidente_id", how="left")
det_pq = det_pq.drop(columns="incidente_id").sort_values("paquete_id")
det_pq.to_excel(PRUEBA / f"detalle_por_paquete_{ETIQUETA}.xlsx", index=False)
print("Agregados en", RES_T.relative_to(ROOT), "· detalle y errores en", PRUEBA.relative_to(ROOT))""")
md("""> **Qué compartir.** Las tablas de las secciones 6, 7 y 10, `reports/prueba/detalle_por_paquete_<ETIQUETA>.xlsx` y
> `reports/prueba/analisis_errores_<ETIQUETA>.xlsx` (solo códigos). No compartir `PRIVADO_*` ni planillas con nombres
> reales.

**Commit después de correr** (antes: *Clear All Outputs*): `config/verdad_*.json` nuevos, `results/prueba/` y este
cuaderno sin salidas.""")


md("""## 12. Datos para el levantamiento de observaciones al plan v04 (R1 a R6 y R8)

Solo conteos, sin nombres de equipos ni direcciones. Usa las variables de las secciones 1 a 5 y no modifica ningún
archivo del repositorio. Cada bloque está protegido: si uno falla, imprime «⚠ Rx no se pudo calcular» y los demás siguen.
Copiar la salida completa de las dos celdas siguientes y pegarla en la pestaña «Datos por solicitar».""")
code('import subprocess\n\ndef _lista(x):\n    if isinstance(x, (list, tuple, set, np.ndarray)):\n        return {str(e).strip() for e in x}\n    return {e.strip() for e in str(x).replace(";", ",").split(",") if e.strip() and e.strip() != "nan"}\n\nep_t = df_epi_t.copy()\nep_t["_lote1"] = ep_t["episodio_id"].isin(ids_prueba)\nep_d = df_epi.copy()\n\ntry:\n    print("=== R1 · Pérdidas de radios sectoriales en los episodios")\n    for nombre, e in (("desarrollo", ep_d), ("prueba · lote 1", ep_t[ep_t["_lote1"]])):\n        g = e.groupby("episodio_id")\n        n_sect = g["origen"].apply(lambda s: int((s == "conectividad_sectorial").sum()))\n        n_nov = g["origen"].apply(lambda s: int(s.isin(["nueva", "conectividad"]).sum()))\n        print(f"{nombre}: {len(n_sect)} episodios · con ≥ 1 pérdida sectorial: {int((n_sect > 0).sum())} · "\n              f"con < 2 novedades no sectoriales: {int((n_nov < 2).sum())} (debe ser 0) · "\n              f"novedades no sectoriales en los episodios con pérdida sectorial: mediana {float(n_nov[n_sect > 0].median()):.0f}")\nexcept Exception as _e:\n    print(\'⚠ R1 no se pudo calcular:\', type(_e).__name__, str(_e)[:200])\n\ntry:\n    print("\\n=== R2 · Pérdidas de conectividad con intervalo real mayor que 900 s (+ 300 s de margen)")\n    # En df_epi_t, «ventana_ts» es la captura de INICIO del episodio; la captura donde se vio cada pérdida es «ventana_id_original».\n    ts_cap = comp_t.drop_duplicates("ventana_id").set_index("ventana_id")["ventana_ts"]\n    cv = pd.DataFrame({"_prev": pd.to_datetime(comp_t.loc[comp_t["completa"], "ventana_ts"])}).dropna().sort_values("_prev")\n    cv["_k"] = cv["_prev"]\n    per = ep_t[ep_t["origen"] == "conectividad"].copy()\n    per["_ts"] = pd.to_datetime(per["ventana_id_original"].map(ts_cap))\n    per = per.dropna(subset=["_ts"]).sort_values("_ts")\n    per = pd.merge_asof(per, cv, left_on="_ts", right_on="_k", allow_exact_matches=False, direction="backward")\n    per["_gap_s"] = (per["_ts"] - per["_prev"]).dt.total_seconds()\n    per["_largo"] = per["_gap_s"] > 1200\n    conf = set(verdades["principal · confirmadas"]["incidente_id"])\n    for nombre, p in (("todos los episodios de prueba reconstruidos", per), ("prueba · lote 1", per[per["_lote1"]])):\n        print(f"{nombre}: {len(p)} pérdidas · con intervalo > 1 200 s: {int(p[\'_largo\'].sum())} "\n              f"en {p.loc[p[\'_largo\'], \'episodio_id\'].nunique()} episodios · "\n              f"intervalo máximo: {p[\'_gap_s\'].max() / 3600:.1f} h")\n    print("Episodios confirmados del lote 1 con alguna pérdida de intervalo largo:",\n          per.loc[per["_largo"] & per["episodio_id"].isin(conf), "episodio_id"].nunique(), "de", len(conf))\nexcept Exception as _e:\n    print(\'⚠ R2 no se pudo calcular:\', type(_e).__name__, str(_e)[:200])\n\ntry:\n    print("\\n=== R3 · Cobertura de la evaluación temprana (primaria ya visible en la primera captura)")\n    ini = episodios_t.set_index("episodio_id")["ventana_id"]\n    ncap = episodios_t.set_index("episodio_id")["n_capturas"]\n    col_v = "ventana_id_original" if "ventana_id_original" in ep_t else "ventana_id"\n    pares_1 = (ep_t[ep_t[col_v] == ep_t["episodio_id"].map(ini)]\n               .assign(_p=lambda d: list(zip(d["NOMBRE DE EQUIPO EN RED"].astype(str).str.strip(), d["alarmName"].astype(str).str.strip())))\n               .groupby("episodio_id")["_p"].agg(set))\n    for k, v in verdades.items():\n        vis = [bool(c & pares_1.get(i, set())) for c, i in zip(v["conjunto"], v["incidente_id"])]\n        multi = v["incidente_id"].map(ncap).gt(1)\n        print(f"{k}: {len(v)} episodios · con más de una captura: {int(multi.sum())} · "\n              f"elegibles en la evaluación temprana: {int(sum(vis))} · primaria posterior a la primera captura: {len(v) - int(sum(vis))}")\nexcept Exception as _e:\n    print(\'⚠ R3 no se pudo calcular:\', type(_e).__name__, str(_e)[:200])\n\ntry:\n    print("\\n=== R4 · ¿Cuántas veces queda primero un evento de pérdida de gestión?")\n    for k, v in verdades.items():\n        ids = set(v["incidente_id"])\n        for met in (METODO_PRINCIPAL, MOTOR_TEMPORAL, LINEA_BASE):\n            r1 = rankings[met]\n            r1 = r1[(r1["rank"] == 1) & r1["incidente_id"].isin(ids)]\n            print(f"{k} · {met}: primero un evento de gestión en {int(r1[\'alarma\'].astype(str).isin(TIPOS_PERDIDA_GESTION).sum())} de {len(ids)}")\nexcept Exception as _e:\n    print(\'⚠ R4 no se pudo calcular:\', type(_e).__name__, str(_e)[:200])\n\ntry:\n    print("\\n=== R5 · Contenido del protocolo congelado y fechas del código de evaluación")\n    print("Claves de protocolo_congelado.json:", sorted(congelado.keys()))\n    for c in ("congelado", "huella_codigo", "corte_reserva", "notas"):\n        print(f"  {c}: {congelado.get(c)}")\n    print("  parámetros:", congelado.get("parametros"))\n    try:\n        log = subprocess.run(["git", "log", "--date=iso", "--format=%h | %ad | %s", "--",\n                              "src/evaluacion.py", "notebooks/09_evaluacion_prueba.ipynb", "tools_build_nb09.py",\n                              "tools_build_nb09_v2.py", "config/protocolo_congelado.json", "config/enmienda_v04.json"],\n                             cwd=str(ROOT), capture_output=True, text=True).stdout\n        print(log or "(sin historial para esos archivos)")\n    except Exception as e:\n        print("git no disponible:", type(e).__name__)\nexcept Exception as _e:\n    print(\'⚠ R5 no se pudo calcular:\', type(_e).__name__, str(_e)[:200])\n\ntry:\n    print("\\n=== R6 · Campo «causa física» de las fichas del lote 1 (solo conteos)")\n    encontrado = False\n    for f in sorted(PRUEBA.glob("*.xlsx")):\n        try:\n            hojas = pd.read_excel(f, sheet_name=None, nrows=500)\n        except Exception:\n            continue\n        for h, d in hojas.items():\n            cc = [c for c in d.columns if "causa" in str(c).lower() and "probable" not in str(c).lower()]\n            if cc and any("paquete" in str(c).lower() for c in d.columns):\n                encontrado = True\n                print(f"{f.name} · hoja «{h}» · columna «{cc[0]}»:")\n                print(d[cc[0]].fillna("(vacío)").astype(str).str.strip().str.lower().value_counts().to_string())\n    if not encontrado:\n        print("No se encontró una columna de causa física en las planillas de reports/prueba. "\n              "Indique a mano cuántos de los 18 confirmados tienen una causa física distinta de «desconocida».")\nexcept Exception as _e:\n    print(\'⚠ R6 no se pudo calcular:\', type(_e).__name__, str(_e)[:200])\n\n')
code("""print("=== R8 · Registro de partición del lote 1")
f = PRUEBA / f"registro_particion_{ETIQUETA}.csv"
if f.exists():
    r = pd.read_csv(f)
    print(f"{f.name}: {len(r)} filas · relacionados con desarrollo: {int(r['relacionado_con_desarrollo'].sum())} · "
          f"en el análisis principal: {int(r['en_analisis_principal'].sum())} · en sensibilidad: {int(r['en_sensibilidad'].sum())}")
else:
    print("No existe", f.name, "en", PRUEBA.relative_to(ROOT), "— avisar para generarlo.")""")

md("""## 13. Instrumentos de verificación (HE1, HE2, HE3 y HE5)

Genera **una sola vez** las planillas para llenar a mano (plan v05, Anexo F). Quedan en `reports/verificaciones/` con
prefijo `INTERNO_`: pueden tener nombres reales para ubicarlos en el gestor, **no se versionan ni se comparten**.
Si un archivo ya existe, no se sobrescribe.""")
code("""from tools.verificaciones import planilla_he1, planilla_he2, planilla_he3, planilla_he5
from src.episodios import marcar_nuevas_por_gestor
VER = ROOT / "reports" / "verificaciones"
VER.mkdir(parents=True, exist_ok=True)

def _libre(p):
    if p.exists():
        print("Ya existe, no se sobrescribe:", p.name)
        return False
    return True

f = VER / "INTERNO_HE2_auditoria.xlsx"
if _libre(f):
    planilla_he2(marcar_nuevas_por_gestor(df_t, comp_t), df_t, f)
    print("HE2 ·", f.name, "· 300 eventos únicos + 300 filas de la concatenación")
f = VER / "INTERNO_HE3_dependencias.xlsx"
if _libre(f):
    planilla_he3(A, f)
    print("HE3 ·", f.name, "· 60 sitios + reserva para reposición")
f = VER / "INTERNO_HE1_validacion.xlsx"
if _libre(f):
    planilla_he1(ROOT / "docs" / "ontologia_v1.ttl", f)
    print("HE1 ·", f.name, "· esquema, ficha de etiquetado y ficha de trazas")
f = VER / "INTERNO_HE5_trazas_lote1.xlsx"
if _libre(f):
    vc = verdades["principal · confirmadas"]
    vc = vc[vc["lote"] == "lote 1"]
    planilla_he5(m_t3p, df_te, vc, f)
    print("HE5 ·", f.name, f"· {len(vc)} trazas de confirmados del lote 1")""")

md("""## 14. Trazas de desarrollo para la interfaz con modelo de lenguaje

Exporta 14 trazas de **desarrollo** (incluido el episodio P12 del piloto) en JSON **seudonimizado** (S-xxx, E-xxxx y
nombres de alarma; sin nombres reales, IP ni objeto gestionado), para desarrollar el prompt. No se usan trazas del
lote 2: con ellas se evaluará la interfaz en febrero, con el prompt congelado. Los JSON quedan en `reports/llm/`
(no se versionan); se copian a la máquina autorizada donde corre el modelo local.""")
code("""from src.piloto import Seudonimos
from src.etiquetado import COL_SITIO
LLM = ROOT / "reports" / "llm"
LLM.mkdir(parents=True, exist_ok=True)
N_TRAZAS = 14
ids, nombres = [], {}
sel_pil = ROOT / "data" / "interim" / "PRIVADO_piloto_seleccion.csv"
if sel_pil.exists():
    sp = pd.read_csv(sel_pil, dtype=str)
    for _, r in sp[sp["paquete_id"] == "P12"].iterrows():
        if r["episodio_id"] in set(df_dev["incidente_id"]):
            ids.append(r["episodio_id"]); nombres[r["episodio_id"]] = "P12"
        else:
            print("⚠ El episodio de P12 no está en el desarrollo reconstruido: se exporta sin él.")
cand_por_ep = df_dev.groupby("incidente_id")["alarmName"].nunique()
pool = sorted(i for i in cand_por_ep[cand_por_ep >= 3].index if i not in ids)
rng = np.random.default_rng(42)
ids += list(rng.choice(pool, size=min(N_TRAZAS - len(ids), len(pool)), replace=False))
seud = Seudonimos()
sitio_de = df_dev.drop_duplicates("NOMBRE DE EQUIPO EN RED").set_index("NOMBRE DE EQUIPO EN RED")[COL_SITIO].astype(str).str.strip()
exportadas = []
for k, iid in enumerate(ids, 1):
    sub = df_dev[df_dev["incidente_id"] == iid]
    ev = m_t3p._eventos(sub)[0]
    p0, desc, sc, Pm = m_t3p._scores(ev)
    eventos = [{"id": f"ev{n + 1:02d}", "equipo": seud.equipo(e), "sitio": seud.sitio(sitio_de.get(e, "")),
                "alarma": str(a), "t_rel_s": round(float(t), 1),
                "clase": "gestion" if str(a) in TIPOS_PERDIDA_GESTION else "alarma"}
               for n, (e, a, t) in enumerate(zip(ev["equipo"], ev["tipo"], ev["t"]))]
    orden = np.argsort(-sc)
    ranking = [{"rank": r + 1, "evento": eventos[i]["id"], "puntaje": round(float(sc[i]), 4),
                "p_espontanea": round(float(p0[i]), 3), "descendencia": round(float(desc[i]), 2)}
               for r, i in enumerate(orden[:5])]
    relaciones = [{"padre": eventos[i]["id"], "hijo": eventos[j]["id"], "prob": round(float(Pm[i, j]), 3)}
                  for i, j in zip(*np.nonzero(Pm >= 0.2))]
    sitios = {sitio_de.get(e, "") for e in ev["equipo"]}
    deps = [{"sitio": seud.sitio(s), "depende_de": seud.sitio(A.at[s, "padre"])}
            for s in sorted(sitios) if s in A.index and isinstance(A.at[s, "padre"], str)]
    nombre = nombres.get(iid, f"D{k:02d}")
    traza = {"episodio": nombre, "conjunto": "desarrollo", "metodo": "T3+ (congelado 16-dic-2026)",
             "eventos": eventos, "ranking": ranking, "relaciones": relaciones, "dependencias": deps}
    with open(LLM / f"traza_{nombre}.json", "w", encoding="utf-8") as fh:
        json.dump(traza, fh, ensure_ascii=False, indent=1)
    exportadas.append(nombre)
seud.guardar()          # agrega al final los seudónimos nuevos (nunca renumera)
print(f"{len(exportadas)} trazas en {LLM.relative_to(ROOT)}:", ", ".join(exportadas))""")

md("""## 15. Análisis secundario v0.4 (solo lote 2)

Se ejecuta solo si la enmienda v0.4 está congelada (`config/enmienda_v04.json`), su código no cambió y hay tandas
del lote 2 con la verdad cerrada. **Nunca se evalúa en el lote 1** (se diseñó con sus errores). Es descriptivo y no
integra la familia confirmatoria.""")
code("""from enmienda_v04.congelar import estado_enmienda
from enmienda_v04.motor_v04 import HawkesV04, COMPONENTES
est_v04 = estado_enmienda(str(ROOT))
v_l2 = {k: v[v["lote"] == "lote 2"] for k, v in verdades.items()}
if not est_v04.get("congelada"):
    print("La enmienda v0.4 no está congelada: no se ejecuta.")
elif not est_v04.get("enmienda_sin_cambios"):
    raise RuntimeError("El código de enmienda_v04/ cambió desde su congelamiento: no se evalúa.")
elif all(len(v) == 0 for v in v_l2.values()):
    print("Sin episodios del lote 2 con verdad cerrada: la v0.4 no se evalúa (solo se evalúa en el lote 2).")
else:
    print("Enmienda congelada el", est_v04["congelado"], "· huella", est_v04["huella_enmienda"])
    rk_v = {"v0.4 completa": HawkesV04(G, J=J, capturas=comp_t, **HP_BASE).fit(df_dev).rankear(df_te, nivel="alarma")}
    for c in COMPONENTES:
        m = HawkesV04(G, J=J, capturas=comp_t, **{x: (x != c) for x in COMPONENTES}, **HP_BASE).fit(df_dev)
        rk_v[f"v0.4 sin {c}"] = m.rankear(df_te, nivel="alarma")
    for nombre_v, v in v_l2.items():
        if len(v) == 0:
            continue
        cl = conglomerados(v)
        filas = []
        refs = {METODO_PRINCIPAL: rankings[METODO_PRINCIPAL], LINEA_BASE: rankings[LINEA_BASE]}
        dets = {}
        for met, rk in {**refs, **rk_v}.items():
            res, det = evaluar_conjunto(rk, v)
            dets[met] = det
            _, clo, chi = ic_conglomerados(det, cl)
            filas.append({"metodo": met, "episodios": len(v), "top_1_alarma": res["top_1_alarma"],
                          "top_1_ic95_conglomerados": f"[{clo:.2f}, {chi:.2f}]", "top_3_alarma": res["top_3_alarma"]})
        t = pd.DataFrame(filas).set_index("metodo")
        comp_v = []
        for frente in (LINEA_BASE, METODO_PRINCIPAL):
            b, c_, p = mcnemar(dets["v0.4 completa"], dets[frente])
            d, clo, chi = ic_conglomerados(dets["v0.4 completa"], cl, det_b=dets[frente])
            comp_v.append({"frente_a": frente, "solo_v04": b, "solo_otro": c_, "diferencia_top1": d,
                           "dif_ic95_conglomerados": f"[{clo:+.2f}, {chi:+.2f}]", "p_mcnemar": p})
        sufijo = "principal" if nombre_v.startswith("principal") else "sensibilidad"
        t.to_csv(RES_T / f"v04_lote2_metricas_{sufijo}.csv")
        pd.DataFrame(comp_v).to_csv(RES_T / f"v04_lote2_comparaciones_{sufijo}.csv", index=False)
        print(f"\\n=== v0.4 · lote 2 · {nombre_v} ({len(v)} episodios)")
        display(t)
        display(pd.DataFrame(comp_v))""")

nb["cells"] = C
nb["metadata"] = {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
                  "language_info": {"name": "python"}}
nbf.write(nb, "notebooks/09_evaluacion_prueba.ipynb")
print("ok", len(C), "celdas")
