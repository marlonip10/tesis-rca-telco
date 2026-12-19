# 07 · Episodios por grupo de dependencia, conectividad y piloto de etiquetado (v0.3)

> Código: `src/grafo.py` (árbol de dependencia), `src/conectividad.py`, `src/episodios.py`, `src/piloto.py`,
> `src/evaluacion.py` (conjunto primario), `src/motor.py`, `src/sintetico.py` · Cuaderno: `notebooks/08_episodios_piloto.ipynb`.
> Reemplaza, para la tesis, la unidad «incidente» del documento 04 (que se conserva para reproducir la v0.2c).

## 1. Por qué cambia la unidad

El NOC no agrupa las alarmas por distancia en el grafo, sino por **grupo de dependencia**: separa las alarmas de los sitios
que dependen de un mismo nodo (distrital, intermedio o de transporte), analiza primero los equipos del nodo principal
(cabecera), revisa si los equipos tienen **conectividad** (una cabecera caída deja sin gestión a todo lo que cuelga de ella)
y sigue las alarmas que **persisten** entre capturas. Lo hace cada hora o antes si hay muchas alarmas. La regla de
«≤ 4 saltos» de la v0.2c no reproducía eso: partía una caída de transporte en varios incidentes y casi no veía el acceso.

## 2. Árbol de dependencia (topología de `red.xlsx`)

| Parte de la red | Regla |
|---|---|
| Acceso | Terminal → Intermedio → Distrital por los enlaces de su CLUSTER (`topologia_ax`). El Distrital engancha al sitio de transporte de su mismo sitio físico (excepciones en `reglas_red.json`). |
| NOC Acceso | Cuelga del NOC Transporte. |
| Transporte · bus | Cada sitio depende de su vecino del bus más cercano al NOC (`topologia_tx`, `Anillo_Logico`). |
| Transporte · anillo | Un sitio del anillo **no** depende de su vecino (una sola falla no lo aísla): depende de las **salidas** del anillo, los sitios por donde se conecta al nivel superior. Un `Anillo_Logico` es anillo si tiene un ciclo, si se cierra por el nivel superior (dos o más salidas) o si se cierra por la RDNFO (respaldo); con una sola salida, es bus. |
| Ruta principal | Por la red propia: los tramos hacia la RDNFO son respaldo. |

Todos los padres están estrictamente más cerca del NOC: el árbol no tiene ciclos. El tipo de nodo (DISTRITAL, CONEXIÓN…) es
descriptivo; la dependencia sale de la topología. `resumen_arbol` lo valida solo con conteos.

## 3. Conectividad

`Communication Status` de los JSON de estado: *Normal* = con gestión, *Interrupted* = sin conectividad. Se cuentan los
**cambios**, no el estado: «pérdida de conectividad» (Normal → Interrupted entre dos capturas observadas) y «recuperación».
La hora del evento es la de la captura; la pérdida ocurrió en los 900 s previos (intervalo de incertidumbre en el motor).
Desconexión ≥ 24 h o sin inicio observado = **crónica** (se registra, no es candidata). Los radios sectoriales solo marcan
su sitio como afectado. Captura incompleta: el gestor sin archivo no se compara con esa captura.

## 4. Episodio

1. **Novedades** de cada captura: alarmas nuevas (no activas en la captura válida anterior del mismo gestor, con hora dentro
   de la ventana) y pérdidas de conectividad.
2. **Grupo**: desde cada sitio afectado se sube por el árbol mientras el padre también esté afectado (los sitios sin equipos
   gestionados se saltan). El sitio más alto es la **cabecera**. Los vecinos afectados de un mismo anillo se juntan
   (corte de fibra entre ambos). Un terminal solo puede ser su propia cabecera. El **NOC** (Transporte o Acceso) no es
   cabecera de otros sitios: sus puertos alarman ante cualquier falla de los anillos y juntarían fallas simultáneas
   distintas; la subida se detiene en el sitio que cuelga del NOC y las alarmas del NOC forman su propio grupo.
3. **Encadenamiento**: el grupo de una captura continúa un episodio abierto si hay ≤ 4 capturas (1 h) entre ambos y están
   relacionados (misma cabecera, sitios en común, la cabecera nueva está aguas arriba, o su padre ya está afectado). No se
   encadena a través de un hueco de más de 1 h. Sensibilidad: 1, 2 y 4 capturas.
4. **Persistentes**: alarmas de los equipos de la cabecera ya activas en la primera captura del episodio. Candidatas si
   empezaron ≤ 1 h antes de la primera novedad; las más antiguas son **crónicas** (con su fecha, no candidatas).
5. Mínimo **2 novedades** por episodio. **Escenario masivo**: ≥ 3 equipos con novedades o ≥ 3 pérdidas de conectividad.
6. **Corte de diagnóstico** = primera captura del episodio. **Tras hueco** = primera captura después de más de 1 h sin
   capturas (noche, domingo, corte): la primaria pudo ocurrir sin observación; se informa aparte.

Columnas por alarma: `origen` (nueva, conectividad, persistente, crónica, conectividad_sectorial, recuperación), `candidato`,
`en_cabecera`. El motor y las referencias solo ven las candidatas.

## 5. Verdad de referencia y métricas

- **Rol por alarma** (experto): primaria / consecuencia / independiente / persistente ajena.
- **Conjunto primario**: el Top-1 acierta si la primera alarma propuesta pertenece al conjunto marcado por el experto.
  También se reporta el Top-1 por **equipo**, Top-3, MRR, equipos revisados y abstención.
- Subgrupos: tipo (transporte/acceso), escenario, tras hueco y **primaria fuera de la cabecera**.
- Comparaciones pareadas: McNemar exacto, IC 95 % bootstrap de la diferencia, corrección de Holm (HE6 y HE4).

## 6. Reserva de prueba (opción B)

Corte = punto medio de las capturas nuevas, calculado solo con los nombres de carpeta: **2026-11-19 14:30:02**. Se calculó
con 493 capturas; luego se recuperaron 16 carpetas cuyo nombre tenía la hora sin cero (antes de las 10:00) y el corte se
**mantuvo** (decisión del 13-dic): desarrollo 573 capturas (321 + 252), reserva 257. Lo anterior
es desarrollo (piloto, ajustes); desde el corte es la **reserva de prueba**, que el código bloquea (`filtrar_reserva`) hasta
congelar el protocolo (`congelar_protocolo` escribe `config/protocolo_congelado.json` con la huella del código). La prueba se
completa con capturas posteriores al congelamiento hasta reunir ≥ 80 episodios confirmados. El protocolo se congeló el
**16-dic-2026**; la reserva dio 55 episodios (sección 10).

## 7. Piloto (Anexo E)

19 paquetes del desarrollo: 6 masivos, 6 puntuales, 6 capturas limpias, 1 incompleta. Dos expertos independientes (una
planilla cada uno, distinto orden), adjudicación y tercer experto si hace falta. Las planillas solo tienen **seudónimos**
estables (S-001, E-0001, G-01) y no tienen IP; la tabla de correspondencias queda en `data/interim/PRIVADO_*` (no versionada,
custodia del coordinador). El piloto mide tiempo por paquete, acuerdo entre expertos (estado, equipo, conjunto) y dudas.

**Resultado (15-dic-2026)**
- Acuerdo entre expertos: estado 78,9 % (kappa 0,70), conjunto primario 94,7 %, kappa del equipo primario 0,93.
- Tiempo medio: 5,0 min por paquete.

**Reglas que confirmaron los expertos**
- **a) Conjunto primario:** las alarmas con la hora más temprana (el mismo segundo) en el equipo o la interfaz donde
  empieza la falla. Las posteriores son consecuencia, aunque sean indicadores físicos (ETH_LOS, RSL_LOW). Si solo hay
  pérdidas de conectividad, la primaria es la del equipo del sitio más alto de cada rama.
- **b) Criterio c:** Sí solo si una alarma o la configuración muestran el mecanismo. Si no, el estado es «probable».

Un preetiquetado automático (propuesta para que el experto la revisara) **no superó la validación**: 50 % de acuerdo en
los paquetes ciegos y anclaje en los revisados. En la prueba se usó solo como control del coordinador, nunca a la vista
de los expertos.

## 8. Simulación

`simular_avalanchas(..., p_aislante=0)` reproduce exactamente la v0.2c. Con `p_aislante > 0`, esa proporción de fallas aísla
los sitios que se quedan sin camino al NOC (todas sus salidas caídas y sin respaldo por la RDNFO): sus equipos solo emiten la alarma de comunicación perdida del gestor y aparece una pérdida de
conectividad en la captura. `verdad_episodios_sim` da la verdad por conjunto primario.

## 9. Congelamiento y método principal

- Antes de congelar, con desarrollo y simulación, se adoptó **T3+**: el motor trata las pérdidas de conectividad y las
  alarmas de comunicación del gestor como consecuencia (puntaje × 0,1). Es el método principal preregistrado; T3 queda
  como ablación.
- `config/protocolo_congelado.json` guarda la fecha, la huella del código y los parámetros. El cuaderno 09 lee de allí
  los hiperparámetros.

## 10. Etiquetado de prueba y evaluación preliminar

- **Reparto:** 55 episodios de la reserva, etiquetados a ciegas. El 20 % lo etiquetaron los dos expertos y el resto se
  repartió entre ellos.
- **Acuerdo en los paquetes dobles:** estado 100 %, conjunto primario 64 %. Los desacuerdos fueron sobre la amplitud del
  conjunto.
- **Adjudicación:** la hizo el coordinador, según las reglas a) y b), y registró quién decidió cada paquete.
- **Verdad final:** 18 confirmados, 26 probables y 11 sin falla.
- **Cierre de la verdad:** antes de evaluar, `config/verdad_prueba.json` guarda la fecha y la huella de la planilla
  adjudicada. El cuaderno 09 se detiene si la planilla cambia después.
- **Evaluación:**
  - Todos los métodos se entrenan solo con desarrollo.
  - El cuaderno verifica que se reconstruyen exactamente los episodios que recibieron los expertos.
  - Análisis principal: los confirmados. Sensibilidad: confirmados más probables.
  - Resultados en `RESULTADOS.md`.

## 11. Limitaciones conocidas

- Una alarma persistente que empezó minutos antes no recibe crédito por sus «descendientes» en el motor (el núcleo temporal
  decae en ~36 s): es un subgrupo a reportar.
- El encadenamiento puede juntar dos fallas seguidas en la misma rama (el experto lo marca como «mezcla»).
- La pérdida de conectividad tiene resolución de 15 min.
- **Diferencia de relojes:** el gestor registra a veces la pérdida de gestión entre 2 y 6 minutos antes que la alarma
  física del equipo que la explica. Afecta a la regla a) y a los métodos basados en el orden temporal.
- La prueba preliminar tiene pocos episodios confirmados (18): los intervalos de confianza son anchos.
