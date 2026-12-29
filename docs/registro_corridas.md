# Registro de corridas y generaciones (desde el plan v06)

Una fila por cada ejecución que produzca o use datos de prueba, trazas o explicaciones. Solo conteos y huellas:
nada de nombres reales, IP ni topología. Se versiona en el repositorio y se informa a Claude para el proyecto.

| Fecha y hora | Responsable | Qué se ejecutó | Sobre qué datos | Huellas / versiones | Resultado (solo conteos) | Commit |
|---|---|---|---|---|---|---|
| 2026-12-28 | Marlon | tools/potencia_he6.py (simulación, sin datos) | Ninguno | semilla 42 | 0,29 / 0,51 / 0,69 / 0,84 / 0,86 / 0,88; conglomerados 0,52 | 9195f9b |
| 2026-12-28 16:34 | Marlon | tools/congelar_enmienda_v04.py (enmienda v0.4 y reglas del plan v06) | Ninguno | enmienda 265f524ee019a657; código e1af9d7f3983b9bb | config/enmienda_v04.json creado | e1e382a |
| 2026-12-28 18:25 | Marlon | nb08 §13: generación de la tanda L2a | capturas 11 a 19-dic; sin capturas el 11, 12, 13 y 17-dic (sin acceso); 152 capturas, 1 incompleta (18-dic) | código e1af9d7f3983b9bb | 55 episodios del lote 1 sin cambios; L2a: 52 episodios (T056 a T107); masivo: A 6, AB 3, B 7; puntual: A 15, AB 7, B 14 | — |
| 2026-12-28 18:31 | Marlon | tools/sortear_revision_l2.py L2a (revisión al azar, semilla 42) | Selección de L2a | semilla 42 | 42 paquetes de un solo experto; 9 sorteados para el segundo experto | — |
| 2026-12-28 18:53 | Marlon | tools/preetiquetar_prueba.py (preetiquetado de control, solo coordinador) | Planilla seudonimizada de L2a | reglas a y b (16-dic) | 52 paquetes preetiquetados; no se muestra a los expertos | — |
