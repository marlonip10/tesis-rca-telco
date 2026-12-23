# Preetiquetado de CONTROL de la prueba (Asistente, 16-dic-2026).
# Solo para el coordinador: nunca se muestra a los expertos y no usa salidas del motor.
# Aplica las reglas a) y b) confirmadas por los expertos el 15-dic-2026.
import re
import sys
import pandas as pd

planilla, salida = sys.argv[1], sys.argv[2]
al = pd.read_excel(planilla, sheet_name="Alarmas", dtype={"evento_id": str})
res = pd.read_excel(planilla, sheet_name="Resumen")
dep = pd.read_excel(planilla, sheet_name="Dependencias")
al["t"] = pd.to_datetime(al["hora_evento_(local)"]).dt.floor("s")

GESTION = {"CONECTIVIDAD_PERDIDA", "NE_COMMU_BREAK", "NE_NOT_LOGIN", "GNE_CONNECT_FAIL",
           "SIM_COMUNICACION_PERDIDA", "The Device is offline", "COMMUN_FAIL"}
# Alarmas que muestran un MECANISMO de falla (criterio c)
MECANISMO = re.compile(r"MW_LOF|MW_RDI|Physical Port Down|ETH_LOS|Link Down|RADIO_RSL_LOW|POWER_ALM|PLA_DOWN|"
                       r"PLA_MEMBER_DOWN|BFD session down|LOS|R_LOF|Remote Fault|Optical Module.*(?:Low|absent)|"
                       r"VOLT|BATT|MAINS|HARD_BAD|BD_STATUS|TEMP", re.I)
# Avisos de degradación o de gestión de software que, solos, no son una falla de red
MENOR = re.compile(r"RSL_BEYONDTH|BER_SD|FADING_MARGIN|DCN_CHANNEL_BITERROR|^LTI$|CLK_|SYNC_C_LOS|SYN_BAD|"
                   r"Overlow Input Power|Software Management|Security Risk|Performance Warning|Half Duplex|"
                   r"copper negotiation|MAC_FCS_EXC|MAC_EXT_EXC|IPv6 status", re.I)


def dependencias(pid):
    d = dep[(dep["paquete_id"] == pid) & dep["que"].str.startswith("sitio afectado")]
    padre, nivel = {}, {}
    for _, r in d.iterrows():
        s = r["que"].split()[-1]
        m = re.search(r"nivel (\d+)", r["detalle"])
        nivel[s] = int(m.group(1)) if m else 99
        m = re.search(r"depende de: ([^·]+?)(?: ·|$)", r["detalle"])
        padre[s] = [x.strip() for x in m.group(1).split(",")] if m and m.group(1).strip() != "—" else []
    return padre, nivel


def raices(sitios, padre):
    """Sitios afectados cuyo padre no está afectado: el sitio más alto de cada rama."""
    return sorted(s for s in sitios if not any(p in sitios for p in padre.get(s, [])))


def descendientes(s, padre):
    hijos, cambio = {s}, True
    while cambio:
        cambio = False
        for x, ps in padre.items():
            if x not in hijos and any(p in hijos for p in ps):
                hijos.add(x)
                cambio = True
    return hijos


fichas, roles = [], []
for _, rs in res.iterrows():
    pid = rs["paquete_id"]
    a = al[al["paquete_id"] == pid].copy()
    padre, nivel = dependencias(pid)
    cand = a[(a["candidata"] == "Sí") & a["origen"].isin(["nueva", "persistente", "conectividad"])]
    gest = cand[cand["alarma"].isin(GESTION)]
    fis = cand[~cand["alarma"].isin(GESTION) & (cand["origen"] != "recuperacion")]
    fis_mec = fis[fis["alarma"].str.contains(MECANISMO) & ~fis["alarma"].str.contains(MENOR)]
    fis_otras = fis[~fis.index.isin(fis_mec.index) & ~fis["alarma"].str.contains(MENOR)]
    prim, indep, notas = set(), set(), []
    est, ca, cb, cc, conf, mezcla, frag = None, "Sí", "Sí", "No", "Media", "No", "No"

    if rs["archivos_faltantes_en_el_corte"] != "ninguno":
        notas.append(f"Faltan archivos en el corte ({rs['archivos_faltantes_en_el_corte']}): revisar si impiden decidir.")
        conf = "Baja"

    base = fis_mec if len(fis_mec) else fis_otras
    # Falla principal = la oleada con más pérdidas de gestión (ventanas de 10 min). Si hay oleada, la primaria se
    # busca entre las alarmas físicas de 15 min antes a 5 min después de su comienzo.
    gn, cerca_ol, oleada_sin_fisica = gest[gest["origen"] == "nueva"], base.iloc[0:0], None
    if len(gn) >= 3:
        ol = gn.assign(b=gn["t"].dt.floor("10min")).groupby("b")["equipo"].nunique()
        if ol.max() >= 3:                       # oleada = 3 o más equipos que pierden la gestión
            tb = gn[gn["t"].dt.floor("10min") == ol.idxmax()]["t"].min()
            cerca_ol = base[(base["t"] >= tb - pd.Timedelta(minutes=15)) & (base["t"] <= tb + pd.Timedelta(minutes=5))]
            if cerca_ol.empty and ol.max() >= 0.5 * gn["equipo"].nunique():
                oleada_sin_fisica = gest[(gest["t"] >= tb - pd.Timedelta(minutes=10)) & (gest["t"] <= tb + pd.Timedelta(minutes=30))]
    if oleada_sin_fisica is not None:
        otras_fallas = fis[~fis["alarma"].str.contains(MENOR)]
        indep |= set(otras_fallas["evento_id"]) | set(gest[~gest.index.isin(oleada_sin_fisica.index) & (gest["t"] < oleada_sin_fisica["t"].min())]["evento_id"])
        if len(otras_fallas):
            mezcla = "Sí"
            notas.append(f"MEZCLA: la falla principal (oleada de {len(oleada_sin_fisica)} pérdidas de gestión desde las "
                         f"{oleada_sin_fisica['t'].min():%d/%m %H:%M:%S}) no tiene alarma física cerca; las "
                         f"{len(otras_fallas)} alarmas físicas del paquete son de otras fallas (independientes).")
        gest, base = oleada_sin_fisica, base.iloc[0:0]
    if len(base):
        # Sitio de inicio: el más alto (menor nivel) con alarma física; dentro de él, la más temprana
        base = base.assign(nv=base["sitio"].map(nivel).fillna(99))
        t0_glob = base["t"].min()
        # Falla principal = la oleada con más pérdidas de gestión (ventanas de 10 min). Si hay oleada, la primaria se
        # busca entre las alarmas físicas de 15 min antes a 5 min después de su comienzo.
        if len(cerca_ol):
            base = base.loc[cerca_ol.index]; t0_glob = base["t"].min()
        # si una alarma física de un sitio más alto ocurre hasta 30 s después de la más temprana, manda el sitio más alto
        ventana = base[base["t"] <= t0_glob + pd.Timedelta(seconds=30)]
        sitio0 = ventana.sort_values(["nv", "t"]).iloc[0]["sitio"]
        en_sitio = base[base["sitio"] == sitio0]
        t0 = en_sitio["t"].min()
        eq0 = en_sitio[en_sitio["t"] == t0]["equipo"].iloc[0]
        # regla a): TODAS las alarmas del primer segundo en el equipo de inicio (como hicieron los expertos en el piloto)
        mismo = cand[(cand["equipo"] == eq0) & (cand["t"] == t0) & ~cand["alarma"].isin(GESTION)]
        prim = set(mismo["evento_id"])
        aguas_abajo = descendientes(sitio0, padre)
        # independientes: alarmas físicas anteriores al inicio, o de sitios fuera de la rama de inicio
        for _, r in fis.iterrows():
            if r["evento_id"] in prim:
                continue
            if r["t"] < t0 - pd.Timedelta(seconds=30) or (r["sitio"] not in aguas_abajo and r["sitio"] in nivel
                                                            and abs((r["t"] - t0).total_seconds()) > 900):
                indep.add(r["evento_id"])
        # efectos visibles: pérdidas de gestión o alarmas en otros sitios aguas abajo, cerca del inicio
        g_ok = gest[(gest["t"] >= t0 - pd.Timedelta(minutes=10)) & (gest["t"] <= t0 + pd.Timedelta(hours=2))]
        otros = fis[(fis["sitio"] != sitio0) & fis["sitio"].isin(aguas_abajo) & ~fis["evento_id"].isin(indep)
                    & (fis["t"] >= t0 - pd.Timedelta(seconds=30)) & (fis["t"] <= t0 + pd.Timedelta(minutes=15))]
        consec = len(g_ok) > 0 or len(otros) > 0
        g_antes = gest[gest["t"] < t0 - pd.Timedelta(minutes=10)]
        if len(g_antes):
            indep |= set(g_antes["evento_id"])
            conf = "Baja"
            notas.append(f"{len(g_antes)} pérdida(s) de gestión ANTERIORES al inicio (más de 10 min) en "
                         + ", ".join(sorted(set(g_antes['sitio']))) + ": otra falla, marcadas como independientes.")
        if len(g_ok) and g_ok["t"].min() < t0:
            notas.append(f"Ojo: la pérdida de gestión aparece {(t0 - g_ok['t'].min()).total_seconds():.0f} s ANTES "
                         "que la alarma física (diferencia de relojes entre el equipo y el gestor).")
        mec = len(fis_mec) > 0
        if mec and consec:
            est, cc, conf = "confirmada y observable", "Sí", ("Alta" if conf != "Baja" else conf)
            notas.append(f"Inicio en {sitio0} ({eq0}) a las {t0:%H:%M:%S}: "
                         + ", ".join(sorted(en_sitio[en_sitio['evento_id'].isin(prim)]['alarma'].unique()))
                         + f"; {len(gest)} pérdidas de gestión y el resto, posteriores, como consecuencia.")
        elif rs["estructura"] == "noc":
            est, cb = "probable", "No aplica"
            notas.append("Grupo del NOC: cambios de protocolo (BGP/IS-IS) cuyo origen está en el par remoto, "
                         "fuera del paquete (criterio c = No).")
        else:
            est = "probable"
            notas.append(f"Primaria propuesta en {sitio0} ({eq0}) a las {t0:%H:%M:%S} ("
                         + ", ".join(sorted(set(cand[cand['evento_id'].isin(prim)]['alarma'])))[:120]
                         + ("" if mec else "; sin alarma de mecanismo")
                         + ("; sin pérdidas de gestión ni efectos en otros sitios" if not consec else "")
                         + "): criterio c = No.")
        if indep:
            mezcla = "Sí"
            notas.append(f"MEZCLA: {len(indep)} alarma(s) anteriores o de otras ramas marcadas como independientes.")
    elif len(gest):
        sitios = set(gest["sitio"])
        rz = raices(sitios, padre)
        for s in rz:
            g = gest[gest["sitio"] == s]
            prim |= set(g[g["t"] == g["t"].min()]["evento_id"])
        est = "probable"
        notas.append("Solo pérdidas de conectividad, sin alarmas que muestren el mecanismo (regla b → probable). "
                     f"Primaria: la pérdida más temprana del sitio más alto de cada rama ({', '.join(rz)}).")
        if len(rz) > 1:
            conf = "Baja"
            notas.append(f"{len(rz)} ramas sin sitio común afectado: posible problema del gestor o de la red de gestión.")
        menores = fis[fis["alarma"].str.contains(MENOR)]
        indep |= set(menores[menores["t"] < gest["t"].min() - pd.Timedelta(seconds=30)]["evento_id"])
    elif len(fis):
        est, ca, cb, cc, conf = "sin alarmas observadas", "No aplica", "No aplica", "No aplica", "Media"
        indep = set(fis["evento_id"])
        notas.append("Solo avisos de degradación o de gestión ("
                     + ", ".join(sorted(fis["alarma"].unique())[:5]) + "), sin pérdida de gestión ni falla visible.")
    else:
        est, ca, cb, cc = "sin alarmas observadas", "No aplica", "No aplica", "No aplica"
        notas.append("Sin novedades candidatas (solo crónicas, sectoriales o recuperaciones).")

    if rs["capturas"] >= 8 and conf != "Baja":
        conf = "Baja"
        notas.append(f"Paquete largo ({rs['capturas']} capturas): varias fallas posibles; la elección de la principal es discutible.")
    if bool(rs["tras_hueco"]) and est in ("probable",) and not len(fis_mec):
        notas.append("Tras hueco: la falla pudo empezar durante el hueco (valorar «primaria fuera de captura»).")
    if est != "confirmada y observable" and est != "sin alarmas observadas" and cc == "Sí":
        cc = "No"
    fichas.append({"paquete_id": pid, "estado": est, "criterio_a": ca, "criterio_b": cb, "criterio_c": cc,
                   "confianza": conf, "mezcla": mezcla, "fragmentado": frag,
                   "n_primarias": len(prim), "t0": (min(al.loc[al["evento_id"].isin(prim), "t"]) if prim else pd.NaT),
                   "justificacion": " ".join(notas)})
    for _, r in a.iterrows():
        e = r["evento_id"]
        rol = ("primaria" if e in prim else "independiente" if e in indep
               else "persistente ajena" if r["origen"] == "cronica" else "consecuencia")
        roles.append({"paquete_id": pid, "evento_id": e, "rol": rol})

fichas, roles = pd.DataFrame(fichas), pd.DataFrame(roles)
# Fragmentación: la misma falla vista en paquetes distintos (inicios a menos de 5 min). Gana el más temprano.
f2 = fichas.dropna(subset=["t0"]).sort_values("t0")
for i, r in f2.iterrows():
    cerca = f2[(f2.index != i) & ((f2["t0"] - r["t0"]).abs() <= pd.Timedelta(minutes=5))]
    if len(cerca):
        fichas.loc[i, "fragmentado"] = "Sí"
        otros = ", ".join(cerca["paquete_id"])
        if r["t0"] > cerca["t0"].min():
            fichas.loc[i, ["estado", "criterio_a", "criterio_c"]] = ["probable", "No", "No"]
            fichas.loc[i, "confianza"] = "Baja"
            fichas.loc[i, "justificacion"] += f" FRAGMENTADO: la misma falla aparece antes en {otros}; la primaria estaría allí."
        else:
            fichas.loc[i, "justificacion"] += f" FRAGMENTADO: la falla sigue en {otros} (este paquete tiene el inicio más temprano)."
fichas = fichas.drop(columns="t0")
info = pd.DataFrame([{"campo": k, "valor": v} for k, v in {
    "elaborado_por": "Claude (asistente de IA), a partir de prueba_TODOS_seudonimizada.xlsx",
    "fecha": "2026-12-16", "momento": "Después del congelamiento y ANTES del etiquetado de los expertos",
    "uso": "SOLO CONTROL DEL COORDINADOR. No se muestra a los expertos. No usa salidas del motor.",
    "metodo": "Reglas a) y b) del 15-dic aplicadas por un script (pre/preetiquetar_prueba.py); las reglas del script se ajustaron revisando a mano unos 20 paquetes.",
    "validez": "En el piloto el preetiquetado alcanzó 50 % de acuerdo en conjunto primario (ciego): úsese como alerta, no como verdad.",
}.items()])
with pd.ExcelWriter(salida) as w:
    fichas.to_excel(w, sheet_name="Fichas", index=False)
    roles.to_excel(w, sheet_name="Roles", index=False)
    info.to_excel(w, sheet_name="Info", index=False)
pd.set_option("display.width", 250, "display.max_colwidth", 140)
print(fichas[["paquete_id", "estado", "confianza", "mezcla", "n_primarias", "justificacion"]].to_string(index=False))
print(fichas["estado"].value_counts())
