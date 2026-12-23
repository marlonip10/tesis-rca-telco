# Enmienda v0.4: motivación y alcance (registro del 24-dic-2026)

**Origen.** Análisis de errores del lote 1 (18 episodios confirmados). T3+ falló en 9. En 7 propuso una consecuencia
posterior a la primaria adjudicada; en 2, una alarma anterior en paquetes con mezcla de fallas.

| Patrón de error (lote 1) | Casos | Componente |
|---|---|---|
| Aviso de equipo fuera de línea que no estaba en la lista de pérdida de gestión | 1 | C1 · gestión ampliada |
| Cambios de estado de protocolo (IPv6, BGP) propuestos como primaria | 3 | C2 · protocolo como consecuencia |
| Pérdida de trama de microondas (MW_LOF) posterior a la primaria | 3 | ninguno específico (C4 ayuda solo si el equipo propuesto es el correcto) |
| Alarma del mismo equipo propuesta antes que su alarma más temprana | 1 | C4 · regla dentro del equipo |
| Puerto físico caído unas 13 h antes de la primaria, tras un hueco de capturas | 1 | ninguno (posible mezcla o desfase de relojes) |
| Intervalo real de capturas mayor que 900 s (compromiso del plan v05) | 142 de 468 pérdidas | C3 · intervalo real |

**Alcance.** La v0.4 se diseñó mirando los errores del lote 1, así que su resultado en el lote 1 **no es evidencia**
y no se informa como tal. Se evalúa solo en el lote 2 como análisis secundario preespecificado (frente a LB y T3+,
McNemar exacto e IC por conglomerados, con ablación de C1 a C4). No entra en la familia confirmatoria HE6/HE4, que
sigue usando el T3+ congelado el 16-dic-2026.

**Congelamiento.** `python tools/congelar_enmienda_v04.py` escribe `config/enmienda_v04.json` con la huella de
`enmienda_v04/` y la del código congelado (`src/`, e1af9d7f3983b9bb). Se ejecuta antes de generar las planillas de
la tanda L2a.
