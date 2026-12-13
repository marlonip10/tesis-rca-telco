# -*- coding: utf-8 -*-
"""
Grafo de conocimiento v1 de la red (Sprint 2 · F3).

Instancia la ontología mínima (docs/03_ontologia.md, docs/ontologia_v1.ttl) a partir de red.xlsx:
  - hoja 'nodos'         -> Sitio y Equipo                    (relación contiene)
  - hoja 'topologia_ax'  -> Enlace de acceso (microondas/fibra), extremoDe y conexionLocal router-IDU
  - hoja 'topologia_tx'  -> Enlace de transporte (fibra, anillos/bus) y extremoDe
  - reglas del NOC       -> engancha: router del nodo distrital (AD) -> router de transporte (TT) del
                            mismo sitio (excepciones en data/raw/reglas_red.json) y NOC Acceso -> NOC Transporte

Granularidad: sitio -> equipo -> extremo de enlace. El puerto NO es un nodo (migra por averías):
queda como atributo dinámico de la alarma (columna moi_puerto de la ingesta).

Uso:
    from src.grafo import construir_grafo, grafo_sitios, jerarquia_sitios, ubicar_alarmas
    G = construir_grafo("data/raw/red.xlsx")
"""
import os
import json
import pandas as pd
import networkx as nx

try:
    from .ingesta import rol_equipo
except ImportError:  # ejecución como script
    from ingesta import rol_equipo

# Reglas de conexión confirmadas con el NOC. Son DATOS DEL OPERADOR (topología): no se escriben en el código.
# Se leen de data/raw/reglas_red.json (no versionado), junto a red.xlsx. Formato: config/reglas_red.ejemplo.json
ENGANCHE_EXCEPCIONES = {}     # {"codigo_router_acceso": "codigo_router_transporte"}
ENLACES_OPTICOS = []          # [["NOMBRE EQUIPO A", "NOMBRE EQUIPO B"], ...]


def cargar_reglas_red(ruta_xlsx):
    """Carga las excepciones de enganche y los enlaces ópticos desde reglas_red.json (misma carpeta que red.xlsx)."""
    global ENGANCHE_EXCEPCIONES, ENLACES_OPTICOS
    ruta = os.path.join(os.path.dirname(os.path.abspath(ruta_xlsx)), "reglas_red.json")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8-sig") as f:          # tolera el BOM que agrega el Bloc de notas
            r = json.load(f)
        ENGANCHE_EXCEPCIONES = dict(r.get("enganche_excepciones", {}))
        ENLACES_OPTICOS = [tuple(x) for x in r.get("enlaces_opticos", [])]
    else:
        print(f"[aviso] No se encontró {ruta}: el grafo se construye sin excepciones de enganche ni enlaces ópticos.")
# Los sitios externos (RDNFO) son rutas de RESPALDO o de agregación de tráfico hacia el NOC:
# la ruta principal de cada sitio se calcula por la red propia (evitar_externos=True).

CLASE_POR_ROL = {
    "router_acceso": "RouterAcceso",
    "router_transporte": "RouterTransporte",
    "router_agregacion_acceso": "RouterAgregacionAcceso",
    "microondas": "EquipoMicroondas",
    "optico_transporte": "EquipoOpticoTransporte",
    "sectorial": "Sectorial",
}
REL_FISICAS = {"conexionLocal", "extremoDe", "engancha"}


def sid(codigo):
    return f"S:{codigo}"


def eid(nombre):
    return f"E:{str(nombre).strip()}"


def lid(codigo):
    return f"L:{codigo}"


def _base(codigo):
    """'XX-0000-AD' -> 'XX-0000' (identifica el sitio físico compartido por acceso y transporte)."""
    return str(codigo).rsplit("-", 1)[0]


def _leer(ruta, hoja):
    d = pd.read_excel(ruta, sheet_name=hoja)
    d.columns = [str(c).strip() for c in d.columns]
    return d


def construir_grafo(ruta_xlsx, incluir_sectoriales=False, verbose=True):
    """Construye el grafo de conocimiento v1 (networkx.Graph) a partir de red.xlsx.

    Nodos: clase ∈ {Sitio, Equipo, Enlace} (+ subclase de la ontología).
    Aristas: rel ∈ {contiene, conexionLocal, extremoDe, engancha}.
    Los avisos de calidad quedan en G.graph['avisos'].
    """
    cargar_reglas_red(ruta_xlsx)
    G = nx.Graph(nombre="Grafo de conocimiento v1 - red Pasco")
    avisos = []
    nodos = _leer(ruta_xlsx, "nodos")
    ax = _leer(ruta_xlsx, "topologia_ax")
    tx = _leer(ruta_xlsx, "topologia_tx")

    # --- sitios (un equipo sin CODIGO DE NODO se agrupa en un sitio provisional)
    def cod_sitio(r):
        c = r["CODIGO DE NODO"]
        if pd.isna(c):
            return f"SIN_CODIGO:{r['NOMBRE DE NODO']}:{r['TIPO DE NODO']}"
        return str(c).strip()
    nodos["_sitio"] = nodos.apply(cod_sitio, axis=1)
    n_sin = int(nodos["CODIGO DE NODO"].isna().sum())
    if n_sin:
        avisos.append(f"{n_sin} equipo(s) sin CODIGO DE NODO: agrupados en un sitio provisional 'SIN_CODIGO:...'")

    for c, g in nodos.groupby("_sitio"):
        r = g.iloc[0]
        red = str(r["Red"]).strip().lower() if "Red" in g.columns and pd.notna(r["Red"]) else ""
        sub = {"tx": "SitioTransporte", "ax": "SitioAcceso"}.get(red, "Sitio")
        G.add_node(sid(c), clase="Sitio", subclase=sub, codigo=c, nombre=str(r["NOMBRE DE NODO"]).strip(),
                   tipo_nodo=str(r["TIPO DE NODO"]).strip(), red=red, cluster="", anillos=[])

    # --- equipos + contiene
    for _, r in nodos.iterrows():
        rol = rol_equipo(r["TIPO"])
        if rol == "sectorial" and not incluir_sectoriales:
            continue
        nom = str(r["NOMBRE DE EQUIPO EN RED"]).strip()
        red = str(r["Red"]).strip().lower() if "Red" in nodos.columns and pd.notna(r["Red"]) else ""
        G.add_node(eid(nom), clase="Equipo", subclase=CLASE_POR_ROL.get(rol, "Equipo"), nombre=nom,
                   tipo=str(r["TIPO"]).strip(), rol=rol, red=red, ip=str(r["IP_Equipo"]).strip(),
                   sitio=r["_sitio"])
        G.add_edge(sid(r["_sitio"]), eid(nom), rel="contiene")

    def equipo(nombre):
        n = eid(nombre)
        if n not in G:
            G.add_node(n, clase="Equipo", subclase="Equipo", nombre=str(nombre).strip(), rol="desconocido",
                       red="", ip="", sitio="", fuera_inventario=True)
            avisos.append(f"Equipo de la topología que no está en 'nodos': {nombre}")
        return n

    # --- enlaces de acceso (árboles por cluster)
    for _, r in ax.iterrows():
        cod = str(r["CODIGO_Enlace"]).strip()
        cluster = str(r["CLUSTER"]).strip()
        medio = "microondas" if "MICRO" in str(r["TIPO DE ENLACE"]).upper() else "fibra"
        L = lid(cod)
        if L not in G:
            G.add_node(L, clase="Enlace", subclase="EnlaceMicroondas" if medio == "microondas" else "EnlaceFibra",
                       codigo=cod, medio=medio, red="ax", cluster=cluster, anillos=[], respaldo=False)
        for k in ("1", "2"):
            s = str(r[f"CODIGO DE NODO_{k}"]).strip()
            if sid(s) in G:
                G.nodes[sid(s)]["cluster"] = cluster
            router = equipo(r[f"NOMBRE DE EQUIPO ROUTER EN NODO_{k}"])
            idu_nom = r.get(f"NOMBRE DE EQUIPO MICROONDAS EN NODO_{k}")
            if medio == "microondas" and pd.notna(idu_nom):
                idu = equipo(idu_nom)
                G.add_edge(idu, L, rel="extremoDe")
                G.add_edge(router, idu, rel="conexionLocal")      # Router N -- IDU N
            else:
                G.add_edge(router, L, rel="extremoDe")             # fibra: el router es el extremo

    # --- enlaces de transporte (anillos / bus); un tramo compartido por 2 anillos es un solo enlace
    for _, r in tx.iterrows():
        a, b = str(r["CODIGO DE NODO1"]).strip(), str(r["CODIGO DE NODO2"]).strip()
        anillo = str(r["Anillo_Logico"]).strip()
        cod = "TX:" + "|".join(sorted([a, b]))
        L = lid(cod)
        if L not in G:
            G.add_node(L, clase="Enlace", subclase="EnlaceFibra", codigo=cod, medio="fibra", red="tx",
                       cluster="", anillos=[], respaldo=False)
        if anillo not in G.nodes[L]["anillos"]:
            G.nodes[L]["anillos"].append(anillo)
        for s, col_eq, col_nom in ((a, "NOMBRE DE EQUIPO EN RED1", "NOMBRE DE NODO1"),
                                   (b, "NOMBRE DE EQUIPO EN RED2", "NOMBRE DE NODO2")):
            if sid(s) not in G:                                    # p. ej. RDNFO (Red Dorsal Nacional)
                G.add_node(sid(s), clase="Sitio", subclase="SitioExterno", codigo=s,
                           nombre=str(r[col_nom]).strip(), tipo_nodo="EXTERNO", red="externo",
                           cluster="", anillos=[])
            if G.nodes[sid(s)].get("subclase") == "SitioExterno":
                G.nodes[L]["respaldo"] = True                      # tramo hacia la RDNFO = ruta de respaldo
            if anillo not in G.nodes[sid(s)]["anillos"]:
                G.nodes[sid(s)]["anillos"].append(anillo)
            if pd.notna(r[col_eq]):
                G.add_edge(equipo(r[col_eq]), L, rel="extremoDe")
            else:
                G.add_edge(sid(s), L, rel="extremoDe")

    def equipos_de(codigo_sitio, roles):
        s = sid(codigo_sitio)
        if s not in G:
            return []
        return [e for e in G.neighbors(s)
                if G.edges[s, e]["rel"] == "contiene" and G.nodes[e].get("rol") in roles]

    # --- enganche acceso -> transporte (regla confirmada con el NOC)
    sitios_tx = [d["codigo"] for _, d in G.nodes(data=True)
                 if d.get("clase") == "Sitio" and d.get("subclase") == "SitioTransporte"]
    por_base = {}
    for c in sitios_tx:
        por_base.setdefault(_base(c), []).append(c)
    distritales = [d["codigo"] for _, d in G.nodes(data=True)
                   if d.get("clase") == "Sitio" and d.get("red") == "ax" and d.get("tipo_nodo") == "DISTRITAL"]
    for c in distritales:
        destino = ENGANCHE_EXCEPCIONES.get(c) or (por_base.get(_base(c)) or [None])[0]
        if not destino:
            avisos.append(f"{c}: sin sitio de transporte para el enganche")
            continue
        ra = equipos_de(c, {"router_acceso"})
        rt = equipos_de(destino, {"router_transporte"})
        if not ra or not rt:
            avisos.append(f"{c} -> {destino}: falta router de acceso o de transporte para el enganche")
        for x in ra:
            for y in rt:
                G.add_edge(x, y, rel="engancha", tipo="acceso-transporte",
                           mismo_sitio=c not in ENGANCHE_EXCEPCIONES)

    # --- NOC Acceso -> NOC Transporte
    noc_ax = [n for n, d in G.nodes(data=True) if d.get("rol") == "router_agregacion_acceso"]
    noc_tx = [d["codigo"] for _, d in G.nodes(data=True)
              if d.get("clase") == "Sitio" and d.get("tipo_nodo") == "NOC Transporte"]
    rt_noc = [e for c in noc_tx for e in equipos_de(c, {"router_transporte"})]
    for x in noc_ax:
        for y in rt_noc:
            G.add_edge(x, y, rel="engancha", tipo="noc", mismo_sitio=False)

    # --- enlaces ópticos OptiX OSN (confirmados con el NOC). Supuesto: cada OptiX está cableado
    #     localmente a los routers de transporte de su sitio (marcado con supuesto=True)
    for a_nom, b_nom in ENLACES_OPTICOS:
        ea, eb = eid(a_nom), eid(b_nom)
        if ea not in G or eb not in G:
            avisos.append(f"Enlace óptico no creado: falta el equipo {a_nom if ea not in G else b_nom}")
            continue
        sa, sb = G.nodes[ea]["sitio"], G.nodes[eb]["sitio"]
        cod = "OPT:" + "|".join(sorted([sa, sb]))
        G.add_node(lid(cod), clase="Enlace", subclase="EnlaceFibra", codigo=cod, medio="optico", red="tx",
                   cluster="", anillos=[], respaldo=False)
        G.add_edge(ea, lid(cod), rel="extremoDe")
        G.add_edge(eb, lid(cod), rel="extremoDe")
    for n, d in list(G.nodes(data=True)):
        if d.get("rol") == "optico_transporte":
            for r_ in equipos_de(d["sitio"], {"router_transporte"}):
                G.add_edge(n, r_, rel="conexionLocal", supuesto=True)

    # --- sectoriales (opcional): cuelgan del router de acceso de su sitio
    if incluir_sectoriales:
        for n, d in list(G.nodes(data=True)):
            if d.get("rol") == "sectorial":
                for r_ in equipos_de(d["sitio"], {"router_acceso"}):
                    G.add_edge(r_, n, rel="conexionLocal")

    # --- equipos sin conexión física (solo 'contiene')
    aislados = [d["nombre"] for n, d in G.nodes(data=True)
                if d.get("clase") == "Equipo" and not any(G.edges[n, m]["rel"] in REL_FISICAS
                                                          for m in G.neighbors(n))]
    if aislados:
        avisos.append(f"{len(aislados)} equipo(s) sin conexión física en la topología: {aislados[:6]}")

    G.graph["avisos"] = avisos
    if verbose:
        print(f"Grafo v1: {G.number_of_nodes():,} nodos | {G.number_of_edges():,} aristas")
        for a in avisos:
            print("  aviso:", a)
    return G


def subgrafo_fisico(G):
    """Solo equipos/enlaces y las relaciones físicas (sin 'contiene')."""
    H = nx.Graph()
    for u, v, d in G.edges(data=True):
        if d["rel"] in REL_FISICAS:
            H.add_node(u, **G.nodes[u]); H.add_node(v, **G.nodes[v]); H.add_edge(u, v, **d)
    return H


def _sitio_de(G, n):
    d = G.nodes[n]
    return d["codigo"] if d.get("clase") == "Sitio" else (d.get("sitio") or None)


def grafo_sitios(G):
    """Proyección a nivel de sitio: dos sitios se unen si un enlace o un enganche conecta sus equipos.

    Si hay varios enlaces entre el mismo par de sitios (p. ej. fibra + óptico) se guardan todos en `enlaces`.
    `respaldo=True` marca las conexiones que solo existen por la RDNFO."""
    H = nx.Graph()
    for _, d in G.nodes(data=True):
        if d.get("clase") == "Sitio":
            H.add_node(d["codigo"], nombre=d.get("nombre"), red=d.get("red"), tipo_nodo=d.get("tipo_nodo"),
                       cluster=d.get("cluster"), subclase=d.get("subclase"))

    def unir(a, b, enlace, medio, red, respaldo):
        if H.has_edge(a, b):
            e = H.edges[a, b]
            e["enlaces"].append(enlace); e["medios"].append(medio)
            e["respaldo"] = e["respaldo"] and respaldo
        else:
            H.add_edge(a, b, enlaces=[enlace], medios=[medio], red=red, respaldo=respaldo)

    for n, d in G.nodes(data=True):
        if d.get("clase") == "Enlace":
            ext = {_sitio_de(G, m) for m in G.neighbors(n) if G.edges[n, m]["rel"] == "extremoDe"}
            ext = sorted(e for e in ext if e)
            if len(ext) >= 2:
                unir(ext[0], ext[1], d["codigo"], d["medio"], d["red"], bool(d.get("respaldo")))
    for u, v, e in G.edges(data=True):
        if e["rel"] == "engancha":
            a, b = _sitio_de(G, u), _sitio_de(G, v)
            if a and b and a != b:
                unir(a, b, f"enganche:{a}->{b}", "enganche", "ax-tx", False)
    return H


def _sin_externos(H):
    """Copia del grafo de sitios sin los sitios externos (RDNFO): solo la red propia."""
    H2 = H.copy()
    H2.remove_nodes_from([n for n, d in H.nodes(data=True) if d.get("subclase") == "SitioExterno"])
    return H2


def red_propia(H):
    """Grafo de sitios solo con la red del operador (sin RDNFO); útil para comparar con/sin respaldo."""
    return _sin_externos(H)


def _nucleo(H):
    return [n for n, d in H.nodes(data=True) if d.get("tipo_nodo") == "NOC Transporte"]


def dependientes_por_sitio(H):
    """Cuántos sitios se quedan sin camino al NOC de transporte si cada sitio falla.

    Usa la red completa, incluida la RDNFO como respaldo: un sitio con ruta alternativa no queda aislado.
    Solo los puntos de articulación del grafo pueden tener dependientes > 0."""
    nucleo = _nucleo(H)
    if not nucleo:
        return {}
    base = set().union(*(nx.node_connected_component(H, t) for t in nucleo))
    out = {}
    for v in nx.articulation_points(H):
        H2 = H.copy(); H2.remove_node(v)
        alcanzables = set().union(*(nx.node_connected_component(H2, t) for t in nucleo if t in H2))
        out[v] = len(base - alcanzables - {v})
    return out


def jerarquia_sitios(G, H=None, evitar_externos=True):
    """Tabla por sitio (insumo de las features topológicas):
    - saltos_al_nucleo: saltos hasta el NOC de transporte por la ruta PRINCIPAL (red propia, sin RDNFO)
    - nivel_arbol_acceso: profundidad en el árbol de su cluster (0 = nodo distrital)
    - dependientes: sitios que pierden conexión al núcleo si este sitio falla (considerando el respaldo RDNFO)
    - es_critico: dependientes > 0
    """
    H = H if H is not None else grafo_sitios(G)
    dep = dependientes_por_sitio(H)
    Hr = _sin_externos(H) if evitar_externos else H
    nucleo = _nucleo(Hr)
    sit_tx = [n for n, d in Hr.nodes(data=True) if d.get("red") == "tx"]
    d_nucleo = nx.multi_source_dijkstra_path_length(Hr, nucleo) if nucleo else {}
    d_tx = nx.multi_source_dijkstra_path_length(Hr, sit_tx) if sit_tx else {}
    filas = []
    for n, d in H.nodes(data=True):
        nivel = d_tx[n] - 1 if d.get("red") == "ax" and n in d_tx else None
        filas.append({"sitio": n, "nombre": d.get("nombre"), "red": d.get("red"), "tipo_nodo": d.get("tipo_nodo"),
                      "cluster": d.get("cluster") or None, "grado": H.degree(n),
                      "saltos_al_nucleo": d_nucleo.get(n), "nivel_arbol_acceso": nivel,
                      "dependientes": dep.get(n, 0), "es_critico": dep.get(n, 0) > 0})
    return pd.DataFrame(filas)


def ruta_al_nucleo(G, codigo_sitio, H=None, evitar_externos=True):
    """Camino de sitios desde `codigo_sitio` hasta el NOC de transporte más cercano (aguas arriba).

    Por defecto es la ruta PRINCIPAL por la red propia; con evitar_externos=False puede usar la RDNFO."""
    H = H if H is not None else grafo_sitios(G)
    if evitar_externos:
        H = _sin_externos(H)
    mejor = None
    for t in _nucleo(H):
        try:
            p = nx.shortest_path(H, codigo_sitio, t)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            continue
        if mejor is None or len(p) < len(mejor):
            mejor = p
    return mejor


# ===================================================================================== árbol de dependencia (v0.3)
def _grupos_topologia(G, Hr):
    """Grupos de la topología tal como vienen en red.xlsx: cada Anillo_Logico de topologia_tx y cada CLUSTER de
    topologia_ax es un grafo de sitios. En transporte los extremos se toman del CÓDIGO del tramo (los dos códigos de
    sitio de la fila de topologia_tx), así un nombre de equipo mal escrito no rompe el anillo; los sitios externos
    (RDNFO) se conservan para saber si el grupo se cierra por la red dorsal.
    Devuelve {nombre: {"red", "H", "tramos", "tramos_externos"}}."""
    grupos = {}
    for n, d in G.nodes(data=True):
        if d.get("clase") != "Enlace" or d.get("medio") == "optico":
            continue
        if d.get("red") == "tx" and str(d.get("codigo", "")).startswith("TX:"):
            ext = str(d["codigo"])[3:].split("|")
            nombres = [f"tx:{a}" for a in d.get("anillos") or []]
        elif d.get("red") == "ax" and d.get("cluster"):
            ext = sorted({_sitio_de(G, m) for m in G.neighbors(n) if G.edges[n, m]["rel"] == "extremoDe"} - {None})
            nombres = [f"ax:{d.get('cluster')}"]
        else:
            continue
        if len(ext) < 2 or ext[0] == ext[1]:
            continue
        for g in nombres:
            info = grupos.setdefault(g, {"red": d.get("red"), "H": nx.Graph(), "tramos": 0, "tramos_externos": 0})
            info["H"].add_edge(ext[0], ext[1])
            info["tramos"] += 1
            info["tramos_externos"] += int(not all(e in Hr for e in ext))
    return grupos


def arbol_dependencia(G, H=None):
    """Árbol (DAG) de dependencia de cada sitio hacia el NOC Transporte, derivado de la topología de red.xlsx.

    Reglas (validadas con el NOC):
      - Acceso: Terminal → Intermedio → Distrital por los enlaces de su CLUSTER; el Distrital engancha al sitio de
        transporte de su mismo sitio físico (reglas de construir_grafo); el NOC Acceso cuelga del NOC Transporte.
      - Transporte, BUS: cada sitio depende de su vecino del bus más cercano al NOC.
      - Transporte, ANILLO: un sitio del anillo NO depende de su vecino (una sola falla no lo aísla): depende de las
        SALIDAS del anillo = los sitios del grupo que lo conectan hacia arriba (vecino fuera del grupo más cercano al NOC).
        Un Anillo_Logico es anillo si tiene un ciclo, o si se cierra por el nivel superior (2+ salidas) o por la RDNFO
        (respaldo); si tiene una sola salida y no se cierra, es BUS.
      - La ruta principal va por la red propia (sin RDNFO). Un sitio sin grupo que lo defina usa el camino más corto.
    Todos los padres están estrictamente más cerca del NOC, así que no hay ciclos.

    Devuelve un DataFrame indexado por sitio con: red, tipo_nodo, nivel (saltos al NOC Transporte), padres (lista),
    padre (principal), estructura (anillo | bus | acceso | noc | sin_ruta), grupo, es_salida, salidas_grupo,
    respaldo_externo, con_equipos, ruta (lista de sitios hasta el NOC por el padre principal), alcanza_noc.
    La tabla de grupos queda en A.attrs['grupos'] y los anillos en A.attrs['aristas_anillo'].
    """
    H = H if H is not None else grafo_sitios(G)
    Hr = _sin_externos(H)
    nucleo = _nucleo(Hr)
    nivel = nx.multi_source_dijkstra_path_length(Hr, nucleo) if nucleo else {}
    grupos = _grupos_topologia(G, Hr)
    con_eq = {d["codigo"]: any(G.edges[n, m]["rel"] == "contiene" for m in G.neighbors(n))
              for n, d in G.nodes(data=True) if d.get("clase") == "Sitio"}

    info_grupo, miembro_de, aristas_anillo = {}, {}, []
    for g, info in grupos.items():
        red, Hg = info["red"], info["H"]
        propios = [s for s in Hg if s in nivel]
        if not propios:
            continue
        ciclo = {s for c in nx.cycle_basis(Hg) for s in c}
        dmin = min(nivel[s] for s in propios)
        # puertas = sitios del grupo que lo conectan hacia ARRIBA (vecino fuera del grupo más cercano al NOC, o el NOC);
        # puertas_rdnfo = sitios del grupo con salida a la red dorsal externa (respaldo)
        puertas = {s for s in propios if nivel[s] == dmin}
        puertas_rdnfo = set()
        for s in propios:
            for u in H.neighbors(s):
                if u in Hg and u in Hr:
                    continue
                if u not in Hr:                                   # sitio externo (RDNFO)
                    puertas_rdnfo.add(s)
                elif H.edges[s, u].get("red") != "ax-tx" and nivel.get(u, 1e9) < nivel[s]:
                    puertas.add(s)
        if red == "tx":
            es_anillo = bool(ciclo) or len(puertas | puertas_rdnfo) >= 2
            motivo = ("ciclo en la topología" if ciclo else "cierra por el nivel superior" if len(puertas) >= 2
                      else "cierra por la RDNFO" if es_anillo else "bus")
            estructura = "anillo" if es_anillo else "bus"
        else:
            es_anillo, motivo, estructura = bool(ciclo), ("ciclo en el cluster" if ciclo else "árbol"), \
                ("anillo" if ciclo else "acceso")
        salidas = sorted(puertas, key=lambda x: (nivel[x], x))
        info_grupo[g] = {"grupo": g, "red": red, "estructura": estructura, "motivo": motivo, "sitios": len(propios),
                         "tramos": info["tramos"], "tramos_rdnfo": info["tramos_externos"], "salidas": salidas,
                         "n_salidas": len(salidas), "n_salidas_rdnfo": len(puertas_rdnfo),
                         "respaldo_externo": bool(puertas_rdnfo)}
        if es_anillo:
            aristas_anillo += [(u, v, g) for u, v in Hg.edges() if u in nivel and v in nivel]
        for s in propios:
            if s in puertas:
                continue
            if es_anillo:                       # depende de las salidas del anillo, no de su vecino
                padres = [p for p in salidas if nivel[p] < nivel[s]]
            else:                               # bus / árbol de acceso: su vecino más cercano al NOC
                padres = sorted(v for v in Hg.neighbors(s) if v in nivel and nivel[v] < nivel[s])
            if padres:
                miembro_de.setdefault(s, []).append((dmin, g, padres, estructura))

    filas = {}
    for s, d in H.nodes(data=True):
        if d.get("subclase") == "SitioExterno":
            continue
        if s not in nivel:
            filas[s] = dict(padres=[], estructura="sin_ruta", grupo=None)
        elif s in nucleo:
            filas[s] = dict(padres=[], estructura="noc", grupo=None)
        elif s in miembro_de:
            opciones = sorted(miembro_de[s])                 # el grupo cuya salida está más cerca del NOC
            dmin = opciones[0][0]
            elegidas = [o for o in opciones if o[0] == dmin]
            padres = sorted({p for o in elegidas for p in o[2]}, key=lambda p: (nivel[p], p))
            filas[s] = dict(padres=padres, estructura=elegidas[0][3], grupo=elegidas[0][1])
        else:                                                 # salida de su(s) grupo(s), distrital, NOC Acceso…
            padres = sorted((v for v in Hr.neighbors(s) if nivel.get(v, 1e9) == nivel[s] - 1), key=lambda p: (nivel[p], p))
            grupo_sal = next((g for g, i in info_grupo.items() if s in i["salidas"]), None)
            estructura = ("noc" if "NOC" in str(d.get("tipo_nodo", "")) else
                          info_grupo[grupo_sal]["estructura"] if grupo_sal else
                          ("acceso" if d.get("red") == "ax" else "bus"))
            filas[s] = dict(padres=padres, estructura=estructura, grupo=grupo_sal)
        f = filas[s]
        f.update(red=d.get("red"), tipo_nodo=d.get("tipo_nodo"), nivel=nivel.get(s), con_equipos=con_eq.get(s, False),
                 padre=f["padres"][0] if f["padres"] else None,
                 es_salida=any(s in i["salidas"] for i in info_grupo.values()),
                 salidas_grupo=info_grupo[f["grupo"]]["salidas"] if f.get("grupo") in info_grupo else [],
                 respaldo_externo=bool(info_grupo.get(f.get("grupo"), {}).get("respaldo_externo", False)))
    A = pd.DataFrame.from_dict(filas, orient="index")
    A.index.name = "sitio"

    def ruta(s):
        r, x = [s], s
        while filas.get(x, {}).get("padre"):
            x = filas[x]["padre"]
            r.append(x)
        return r
    A["ruta"] = [ruta(s) for s in A.index]
    A["alcanza_noc"] = [bool(nucleo) and r[-1] in nucleo for r in A["ruta"]]
    A.attrs["grupos"] = pd.DataFrame(list(info_grupo.values()))
    A.attrs["aristas_anillo"] = aristas_anillo
    return A


def ancestros(A, s, _cache=None):
    """Todos los sitios aguas arriba de `s` (por cualquiera de sus padres)."""
    if _cache is not None and s in _cache:
        return _cache[s]
    out, pila = set(), list(A.at[s, "padres"]) if s in A.index else []
    while pila:
        p = pila.pop()
        if p not in out:
            out.add(p)
            pila.extend(A.at[p, "padres"] if p in A.index else [])
    if _cache is not None:
        _cache[s] = out
    return out


def dependientes(A, s):
    """Sitios aguas abajo de `s` (los que tienen a `s` entre sus ancestros)."""
    cache = {}
    return sorted(x for x in A.index if s in ancestros(A, x, cache))


def resumen_arbol(A, G=None):
    """Validación del árbol SOLO con conteos (sin nombres): apto para mostrar o pegar en el chat."""
    gr = A.attrs.get("grupos", pd.DataFrame())
    dist = A[(A["red"] == "ax") & (A["tipo_nodo"] == "DISTRITAL")]
    dist_sin_tx = sum(1 for s in dist.index
                      if not any(A.at[p, "red"] == "tx" for p in A.at[s, "padres"] if p in A.index))
    filas = [
        ("sitios en el árbol", len(A)),
        ("llegan al NOC Transporte", int(A["alcanza_noc"].sum())),
        ("sin ruta al NOC (red propia)", int((A["estructura"] == "sin_ruta").sum())),
        ("anillos de transporte", int(((gr.get("red") == "tx") & (gr.get("estructura") == "anillo")).sum()) if len(gr) else 0),
        ("buses de transporte", int(((gr.get("red") == "tx") & (gr.get("estructura") == "bus")).sum()) if len(gr) else 0),
        ("grupos tx con respaldo por RDNFO", int(((gr.get("red") == "tx") & gr.get("respaldo_externo", False)).sum()) if len(gr) else 0),
        ("clusters de acceso", int((gr.get("red") == "ax").sum()) if len(gr) else 0),
        ("clusters de acceso con anillo", int(((gr.get("red") == "ax") & (gr.get("estructura") == "anillo")).sum()) if len(gr) else 0),
        ("sitios con 2+ padres (salidas dobles de anillo)", int((A["padres"].map(len) >= 2).sum())),
        ("distritales sin enganche a transporte", dist_sin_tx),
        ("sitios sin equipos gestionados", int((~A["con_equipos"]).sum())),
        ("nivel máximo (saltos al NOC)", int(A["nivel"].max()) if A["nivel"].notna().any() else None),
    ]
    if G is not None:
        H = grafo_sitios(G)
        filas.append(("sitios de 'nodos' sin enlaces en la topología", int(sum(1 for s in A.index if H.degree(s) == 0))))
    tabla = pd.DataFrame(filas, columns=["comprobación", "valor"])
    por_tipo = (A.groupby(["red", "tipo_nodo"]).agg(sitios=("nivel", "size"), nivel_medio=("nivel", "mean"),
                                                      dependen_de_anillo=("estructura", lambda x: int((x == "anillo").sum())))
                .round(1).reset_index())
    return tabla, por_tipo


def grupos_transporte(A):
    """Anillos y buses de transporte, SIN nombres (tx-1, tx-2…): para validar contra lo que conoce el NOC."""
    gr = A.attrs.get("grupos", pd.DataFrame())
    if not len(gr):
        return pd.DataFrame()
    t = gr[gr["red"] == "tx"].sort_values(["estructura", "sitios"], ascending=[True, False]).reset_index(drop=True)
    t.insert(0, "grupo_tx", [f"tx-{k + 1}" for k in range(len(t))])
    return t[["grupo_tx", "estructura", "motivo", "sitios", "tramos", "tramos_rdnfo", "n_salidas", "n_salidas_rdnfo"]]


def ubicar_alarmas(df, G, col="NOMBRE DE EQUIPO EN RED"):
    """Relación ocurreEn: añade `nodo_grafo` (id del equipo en el grafo) y `en_grafo`."""
    out = df.copy()
    ids = out[col].astype(str).str.strip().map(eid)
    out["nodo_grafo"] = ids.where(ids.isin(pd.Index(list(G.nodes))))
    out["en_grafo"] = out["nodo_grafo"].notna()
    return out


def resumen_grafo(G):
    """Conteos por clase/subclase de nodo y por tipo de relación."""
    nodos = pd.DataFrame([(d.get("clase"), d.get("subclase")) for _, d in G.nodes(data=True)],
                         columns=["clase", "subclase"]).value_counts().rename("n").reset_index()
    rels = pd.Series([d["rel"] for *_, d in G.edges(data=True)]).value_counts().rename("n")
    return nodos, rels.rename_axis("relacion").reset_index()


def exportar_grafo(G, carpeta):
    """Guarda el grafo en GraphML (Gephi / yEd) y JSON (node-link)."""
    os.makedirs(carpeta, exist_ok=True)
    H = G.copy()
    H.graph = {"nombre": G.graph.get("nombre", "")}
    for _, d in list(H.nodes(data=True)) + [(None, e) for *_, e in H.edges(data=True)]:
        for k, v in list(d.items()):
            if isinstance(v, (list, tuple, set)):
                d[k] = ";".join(map(str, v))
            elif v is None:
                d[k] = ""
    nx.write_graphml(H, os.path.join(carpeta, "grafo_v1.graphml"))
    from networkx.readwrite import json_graph
    try:
        data = json_graph.node_link_data(H, edges="edges")
    except TypeError:                                           # networkx < 3.4
        data = json_graph.node_link_data(H)
    with open(os.path.join(carpeta, "grafo_v1.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return os.path.join(carpeta, "grafo_v1.graphml")


if __name__ == "__main__":
    import sys
    ruta = sys.argv[1] if len(sys.argv) > 1 else "data/raw/red.xlsx"
    G = construir_grafo(ruta)
    nodos, rels = resumen_grafo(G)
    print(nodos.to_string(index=False)); print(rels.to_string(index=False))
    print("Exportado:", exportar_grafo(G, "data/processed"))
