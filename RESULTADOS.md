# Resultados del motor de inferencia (v0.2c, cierre del Sprint 2, y v0.3, diciembre 2026)

> **Nota sobre los datos.** Este repositorio es público y **no contiene datos del operador** (alarmas, inventario,
> topología, IPs ni nombres de equipos). Los notebooks se publican sin salidas y se ejecutan en la máquina autorizada
> del operador. Aquí se resumen los resultados agregados, que no permiten reconstruir la red.

## Arquitectura de la solución

![Arquitectura](docs/figuras_publicas/fig_arquitectura.png)

## Datos procesados (agregados)

| Indicador | Valor |
|---|---|
| Descargas del gestor NCE analizadas | 313 ventanas (2 al 15 de octubre de 2026) |
| Alarmas de red (sin radios hacia clientes) | 51 533 |
| Alarmas nuevas / reaparecidas (crónicas, descartadas) | 1 346 / 538 |
| Incidentes delimitados (alarmas nuevas conectadas, ≤ 4 saltos, ≥ 3 alarmas) | 44 (697 alarmas; 43 de transporte y 1 de acceso) |
| Grafo de conocimiento | 1 184 nodos, 1 586 relaciones, un componente conectado |
| Ontología v1 | 17 clases, 10 propiedades de objeto, 14 de datos |

## Motor v1: proceso de Hawkes topológico (`src/motor.py`, `notebooks/07_motor_v1.ipynb`)

Aprende **sin etiquetas** qué tipo de alarma dispara a cuál (α), restringido por la topología (atenuación por salto y
dirección aguas abajo), y ordena los equipos de cada incidente por `P(espontánea) × (1 + alarmas que explica)`.

### Evaluación con causa conocida (avalanchas simuladas sobre la topología real; 4 particiones temporales)

| Método | Top-1 | Top-3 | MRR | Equipos revisados |
|---|---|---|---|---|
| **T3 · Motor v1 (Hawkes topológico)** | **0,914 ± 0,040** | **0,986 ± 0,017** | **0,944 ± 0,027** | **1,17 ± 0,09** |
| T3 sin dirección aguas abajo (ablación) | 0,857 ± 0,041 | 0,943 ± 0,033 | 0,907 ± 0,026 | 1,34 ± 0,10 |
| T0′ · la más severa primero | 0,514 ± 0,070 | 0,893 ± 0,043 | 0,709 ± 0,037 | 1,88 ± 0,10 |
| T1 · la más cercana al núcleo primero | 0,457 ± 0,052 | 0,928 ± 0,028 | 0,684 ± 0,027 | 1,90 ± 0,07 |
| T0 · por hora de llegada | 0,357 ± 0,076 | 0,764 ± 0,049 | 0,587 ± 0,046 | 2,62 ± 0,25 |

McNemar T3 frente a T0′: 56 incidentes acertados solo por el motor y 0 solo por la referencia (p < 0,001).
Detalle por partición: [`results/motor_v1/`](results/motor_v1/).

![Resultados por método](docs/figuras_publicas/fig_simulacion.png)

![Atributos de la causa raíz frente al resto](docs/figuras_publicas/fig_features_sim.png)

### Lo que aprendió el motor en la red real (sin etiquetas ni manuales)

| Par causa → efecto | α |
|---|---|
| Local Fault Alarm → Interface IPv6 status changed | 1,27 |
| L3VPN VRF Down → Bgp Peer Backward Transition | 1,12 |
| R_LOS → MUT_LOS | 0,96 |
| Interface IPv6 status changed → IS-IS Adjacency Changed | 0,90 |
| Alarm of failed LAG negotiation → Alarm that all LAG bandwidth is lost | 0,88 |
| NE_NOT_LOGIN → NE_COMMU_BREAK | 0,76 |

Versión v0.2c, ejecutada en la máquina del operador el 22-nov-2026; los resultados de la simulación coinciden exactamente
con los del entorno de desarrollo.

## Versión v0.3: episodios por grupo de dependencia (diciembre 2026)

> La sección anterior se conserva tal cual: es el resultado de la v0.2c que cita el plan de tesis. La v0.3 cambia la
> unidad de análisis y amplía los datos, así que sus cifras **no reemplazan** a las anteriores: se comparan con ellas.
> Detalle del método en [`docs/07_episodios_v03.md`](docs/07_episodios_v03.md).

**Qué cambió.** La unidad ya no es el incidente de una ventana (≤ 4 saltos), sino el **episodio por grupo de dependencia**,
como trabaja el NOC: los sitios afectados que cuelgan de una misma cabecera según la topología, en una o varias capturas
encadenadas, con las **pérdidas de conectividad de gestión** de los equipos como evento. El acierto se mide por **conjunto
primario** (la alarma propuesta pertenece al conjunto adjudicado por los expertos). Las capturas desde el 19-nov-2026 14:30
forman una **reserva de prueba** bloqueada en el código hasta congelar el protocolo.

### Datos del período de desarrollo (agregados)

| Indicador | v0.2c | v0.3 (desarrollo) |
|---|---|---|
| Capturas | 313 (2 al 15-oct) | 573 (2-oct al 19-nov); reserva de prueba: 257 |
| Alarmas de red | 51 533 | 124 225 |
| Alarmas nuevas | 1 346 | 2 580 |
| Unidad de evaluación | 44 incidentes (43 de transporte, 1 de acceso) | 168 episodios (86 de transporte, 82 de acceso) |
| Escenario | — | 75 masivos y 93 puntuales; 43 solo con pérdidas de conectividad |
| Observados tras un hueco de captura (noche, domingo) | — | 69 (41 %) |

De los 104 incidentes que la regla v0.2c encuentra en el desarrollo, 92 quedan enteros dentro de un episodio v0.3.
El árbol de dependencia derivado de la topología fue validado en conteos con el NOC (todos los sitios llegan al NOC).

### Motor en la red real (sin etiquetas)

El EM converge en 11 a 12 iteraciones y la rapidez del núcleo es estable entre particiones: β ≈ 0,031 s⁻¹ (influencia de
~32 s), frente a 0,028 s⁻¹ con los incidentes v0.2c.

### Simulación con fallas que aíslan sitios (media de 4 particiones temporales)

El 30 % de las fallas simuladas deja sitios sin camino al NOC: sus equipos dejan de emitir alarmas propias y aparece una
pérdida de conectividad en la captura. Es un escenario más difícil que el de la v0.2c (que con la configuración original
sigue dando exactamente los mismos números de la tabla anterior).

| Método | Top-1 (conjunto primario) | Top-3 | MRR | Equipos revisados |
|---|---|---|---|---|
| **T3 · Motor (Hawkes topológico)** | **0,699** | **0,952** | **0,831** | **1,49** |
| Línea base: la más severa, luego la más temprana | 0,624 | 0,851 | 0,755 | 2,41 |
| T1 · la más cercana al núcleo primero | 0,574 | 0,918 | 0,751 | 1,83 |
| T0 · por hora de llegada | 0,430 | 0,817 | 0,638 | 3,02 |

La ventaja del motor se reduce a 7,5 puntos de Top-1 (frente a 40 en la v0.2c), aunque sigue reduciendo los equipos que
revisa el operador (1,5 frente a 2,4). Es una señal para el ajuste en desarrollo antes del congelamiento; la medición
válida para las hipótesis será con las etiquetas de los expertos. Detalle: [`results/motor_v1/por_fold_sintetico_v03.csv`](results/motor_v1/por_fold_sintetico_v03.csv).

## Limitaciones y próximos pasos

- La exactitud proviene de una **simulación** que favorece la restricción topológica del motor: es un techo optimista.
  La métrica de la tesis será la medida con la etiqueta **oro** (NOC), hoy en revisión, y la **plata** (manuales Huawei).
- Versiones: `v0.2b` (primera corrida real) → `v0.2c` (estructura de parentesco acíclica, hora del evento,
  particiones por incidentes). En la simulación, el Top-1 pasó de 0,772 a 0,914.
- v0.3: el piloto de etiquetado (19 paquetes, dos expertos, Anexo E del plan) cierra el protocolo; luego se congela y se
  evalúa una sola vez sobre la reserva de prueba y las capturas posteriores.
- Siguiente: ajuste del motor en desarrollo (pérdidas de conectividad y alarmas de comunicación como consecuencias),
  búsqueda de hiperparámetros y capa GraphRAG + LLM (Sprint 5).
