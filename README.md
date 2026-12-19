# Tesis MIA — Identificación de alarmas primarias en una red de telecomunicaciones mediante grafos heterogéneos e inferencia

Repositorio de trabajo de la tesis. Metodología **CRISP-DM**, organizada por sprints
(ver tablero de Trello). Arquitectura híbrida/neuro-simbólica:
**ontología + grafo de conocimiento + motor de inferencia causal (Hawkes topológico ↔ GNN) + GraphRAG/LLM**.

## Estructura del repositorio

Leyenda: ✓ se publica en GitHub · X solo en la máquina autorizada (datos del operador, no se versiona)

```
tesis-rca-telco/
├── README.md            ✓ este archivo
├── RESULTADOS.md        ✓ resumen público de resultados del motor v1 (cifras agregadas y gráficos)
├── requirements.txt     ✓ librerías de Python
├── .gitignore           ✓ reglas de lo que NO se sube
├── config/
│   ├── reglas_red.ejemplo.json   ✓ plantilla con valores ficticios de reglas_red.json
│   ├── protocolo_congelado.json  ✓ se crea UNA vez al congelar el protocolo (fecha + huella del código; sin datos)
│   └── verdad_prueba.json        ✓ cierre de la verdad de la prueba (fecha + huella de la adjudicación; sin datos)
├── data/                X nada de esta carpeta se publica (solo los .gitkeep)
│   ├── raw/             X ventanas DD_MM_AAAA_HH_MM_SS/*.json + red.xlsx + reglas_red.json
│   ├── interim/         X intermedios + PRIVADO_correspondencias.xlsx (seudónimo ↔ nombre real) + mapa del piloto
│   └── processed/       X salidas regenerables: dataset_consolidado.*, alarmas_sectoriales.csv, grafo_v1.*
├── notebooks/           ✓ sin salidas (nbstripout) · 01 ingesta · 02 EDA · 03 baseline · 04 grafo
│                        #   05 etiquetado y validación (v0.2c) · 06 features · 07 motor v1 + resultados por fold
│                        #   08 episodios, conectividad, piloto y etiquetado de prueba (v0.3)
│                        #   09 evaluación en la prueba (reserva) · resultado preliminar
├── src/                 ✓ ingesta.py · baseline.py · grafo.py · visual.py (grafos interactivos)
│                        #   etiquetado.py (incidentes, plata/oro) · evaluacion.py (folds, métricas)
│                        #   sintetico.py (avalanchas simuladas) · manuales.py (reglas desde PDF Huawei)
│                        #   features.py · motor.py (Hawkes topológico) · tracking.py (MLflow)
│                        #   v0.3: conectividad.py · episodios.py (grupo de dependencia, reserva) · piloto.py
├── docs/                ✓ entregables (Markdown) + ontología (.ttl) + catálogo y reglas de los manuales (.csv)
│   ├── figuras/         X figuras con la topología (grafo_*.png)
│   └── figuras_publicas/ ✓ figuras sin datos de la red (arquitectura, metodología, resultados simulados)
├── reports/             X vistas interactivas (.html), planillas (.xlsx), piloto/ y prueba/ (planillas de los expertos) y demos
│   ├── sprint1/
│   └── sprint2/
├── results/
│   ├── baseline/        X rankings por ventana (listan equipos)
│   ├── motor_v1/        ✓ métricas por partición de la simulación (resumen_*.csv, resumen_motor_v1.json)
│   └── prueba/          ✓ métricas agregadas de la prueba preliminar (metricas_*.csv, comparaciones_*.csv, resumen_prueba.json)
└── mlruns/              X base local de MLflow y modelos .pkl: `mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db`
```

## Reglas de versionado (importante)

- **Repositorio público sin datos del operador.** No se suben las ventanas del NCE, `red.xlsx`, las reglas de
  conexión de la red (`data/raw/reglas_red.json`), las vistas HTML, las planillas, los modelos `.pkl` ni la base de
  MLflow: todos llevan topología, IPs o nombres de equipos. Las credenciales del scraping nunca entran al repositorio.
- Los notebooks se publican **sin salidas** (filtro `nbstripout`); los resultados agregados están en
  [`RESULTADOS.md`](RESULTADOS.md) y en `results/motor_v1/` y `results/prueba/`.
- `data/raw/reglas_red.json` guarda las excepciones de enganche y los enlaces ópticos confirmados con el NOC;
  su formato está en `config/reglas_red.ejemplo.json` (valores ficticios).
- Lo que está en `data/processed/` se regenera corriendo los notebooks 01 y 04 (o `python src/ingesta.py` y
  `python src/grafo.py`).

## Versión v0.3 (diciembre 2026)

Cambios (detalle en [`docs/07_episodios_v03.md`](docs/07_episodios_v03.md)):

- **Episodio por grupo de dependencia** (reemplaza al incidente de ≤ 4 saltos): árbol de dependencia desde la topología de
  `red.xlsx` (anillos → salida del anillo; buses → vecino; acceso → distrital → transporte), cabecera = sitio afectado más alto,
  encadenamiento de capturas (≤ 4), alarmas persistentes de la cabecera (≤ 1 h) y crónicas, mínimo 2 novedades, «tras hueco».
- **Conectividad**: eventos de pérdida/recuperación desde `Communication Status`; desconexiones crónicas aparte.
- **Reserva de prueba** desde 2026-11-19 14:30:02, bloqueada en el código hasta congelar el protocolo.
- **Piloto de etiquetado** (19 paquetes, dos expertos, seudónimos) y adjudicación; métrica por **conjunto primario**.
- El consolidado se **reconstruye solo** cuando se agregan capturas (`cargar_dataset`); las capturas incompletas no inflan
  las alarmas «nuevas».
- Simulación con fallas que aíslan sitios (`p_aislante`); con `p_aislante=0` da los mismos números de la v0.2c.
- `reglas_red.json` se lee aunque tenga BOM (Bloc de notas).
- **Reglas confirmadas en el piloto (15-dic-2026):**
  - a) El conjunto primario son las alarmas del primer segundo en el equipo o la interfaz donde empieza la falla.
  - b) Una etiqueta solo es «confirmada» si una alarma muestra el mecanismo de la falla.
- **Motor T3+** (método principal preregistrado): las pérdidas de conectividad y de gestión cuentan como consecuencia.
- **Congelamiento del protocolo (16-dic-2026)** y **etiquetado de prueba**: 55 episodios de la reserva, a ciegas, por dos
  expertos (20 % por ambos), con adjudicación. La verdad se cerró con una huella (`config/verdad_prueba.json`).
- **Evaluación preliminar** (cuaderno 09): resultados en [`RESULTADOS.md`](RESULTADOS.md). Se ampliará con las capturas
  posteriores al 10-dic-2026 sin cambiar el motor.

## Puesta en marcha

```bash
python -m venv .venv            # en Windows: C:\Entornos_PY\venv_tesis_rca
pip install -r requirements.txt
# copiar las ventanas, red.xlsx y reglas_red.json en data/raw/ y correr los notebooks en orden: 01 → 02 → 03 → 04 → 05 → 06 → 07 → 08
# el 09 (evaluación en la prueba) se corre solo con el protocolo congelado y la verdad adjudicada
# ver los experimentos registrados:  mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db
```

## Mapa tarjeta de Trello → entregable

### Sprint 1 (cerrado)

| Tarjeta | Entregable en el repo |
|---|---|
| Comprensión del negocio y objetivos | `docs/01_comprension_negocio.md` |
| Comprensión de los datos: inventario | `docs/02_diccionario_datos.md` (+ Word/PDF en `reports/sprint1/`) |
| Script reproducible de ingesta + preprocesado | `src/ingesta.py` + `notebooks/01_presentacion_dataset.ipynb` |
| Notebook de EDA | `notebooks/02_eda.ipynb` |
| Baseline mínimo + logs | `src/baseline.py` + `notebooks/03_baseline.ipynb` + `results/baseline/` |
| Demo interna Sprint 1 | `reports/sprint1/` (guion, PPT de operacionalización, PPT del problema) |

### Sprint 2 (en curso)

| Tarjeta | Entregable en el repo |
|---|---|
| Grafo de conocimiento v1 + ontología mínima | `docs/03_ontologia.md` + `docs/ontologia_v1.ttl` + `src/grafo.py` + `src/visual.py` + `notebooks/04_grafo.ipynb` + vistas `reports/sprint2/grafo_*.html` |
| Protocolo de validación | `docs/04_protocolo_validacion.md` + `docs/reglas_causales_huawei.csv` + `docs/catalogo_alarmas.csv` + `src/etiquetado.py` + `src/evaluacion.py` + `src/sintetico.py` + `src/manuales.py` + `notebooks/05_etiquetado_validacion.ipynb` + `reports/sprint2/planilla_oro_NOC.xlsx` + `reports/sprint2/revision_reglas_RTN320.xlsx` |
| Ingeniería de atributos (features) | `docs/05_features.md` + `src/features.py` + `notebooks/06_features.ipynb` |
| Motor de inferencia v1 | `docs/06_motor_v1.md` + `src/motor.py` + `notebooks/07_motor_v1.ipynb` |
| Resultados por fold (preliminares) | `notebooks/07_motor_v1.ipynb` §6–7 + `results/motor_v1/` (simulación) |
| Demo + breve informe | *pendiente* → `reports/sprint2/` |
| v0.3 · Episodios, conectividad y piloto (Anexo E) | `docs/07_episodios_v03.md` + `src/conectividad.py` + `src/episodios.py` + `src/piloto.py` + `notebooks/08_episodios_piloto.ipynb` + `reports/piloto/` (X) |
| v0.3 · Congelamiento, etiquetado de prueba y evaluación preliminar | `config/protocolo_congelado.json` + `config/verdad_prueba.json` + `notebooks/08_episodios_piloto.ipynb` §9–12 + `notebooks/09_evaluacion_prueba.ipynb` + `results/prueba/` + `reports/prueba/` (X) |

### Sprint 3 (adelantado)

| Tarjeta | Entregable en el repo |
|---|---|
| Primeros experimentos de MLOps | `src/tracking.py` (MLflow: parámetros, métricas por fold, huellas de datos, versión de reglas, modelo) · *pendiente:* versionado de datasets con DVC |

## Grafos interactivos

`src/visual.py` genera páginas HTML con vis-network (incrustada desde el paquete `pyvis`, funciona sin internet): se
arrastran los nodos, se acerca con la rueda, al pasar el cursor aparecen los datos, se busca por código y se filtra
desde la leyenda. En el notebook se ven con `mostrar(html)`; `guardar_html` las deja en `reports/sprint2/`.

## Convención de commits

`tipo(sprintX): descripción` — tipos: `feat`, `fix`, `docs`, `data`, `chore`, `exp`.
Ej.: `feat(sprint2): grafo de conocimiento v1 y ontología mínima`.
Se recomienda referenciar la tarjeta de Trello en el cuerpo del commit.
