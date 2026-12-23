# Interfaz con modelo de lenguaje local (diseño, v0)

**Objetivo.** Convertir la traza del motor T3+ en una explicación en español para el operador del NOC, sin que el
modelo diagnostique. El modelo solo redacta lo que la traza contiene; un verificador automático comprueba cada
afirmación contra la traza. Apoya la evaluación de HE5 (trazas verificables ≥ 80 %).

## Flujo

1. **Traza** (nb09, sección 14): JSON seudonimizado por episodio con `eventos` (ev01…, equipo E-xxxx, sitio S-xxx,
   alarma, t_rel_s, clase), `ranking` (puesto, evento, puntaje, p_espontanea, descendencia), `relaciones`
   (padre → hijo con probabilidad ≥ 0,2) y `dependencias` (sitio → sitio aguas arriba).
2. **Prompt** (`tools/llm_interfaz.py`): reglas fijas (usar solo la traza; la primaria es el puesto 1; cada afirmación
   cita su evidencia; abstenerse si no hay base) y salida JSON con afirmaciones tipadas: `primaria`, `relacion`,
   `tiempo`, `dependencia`, `espontanea`.
3. **Modelo local** en la máquina autorizada con GPU, por una API compatible con OpenAI (Ollama, llama.cpp, vLLM o
   LM Studio). Temperatura 0 y semilla 42.
4. **Verificador automático**: los cuatro criterios de la ficha de trazas.

| Criterio de HE5 | Comprobación automática |
|---|---|
| Elementos recuperables | Todo ev/E-/S- citado existe en la traza; sin direcciones IP |
| Relaciones existentes | Cada `relacion` y `dependencia` está en la traza |
| Secuencia consistente | `tiempo`: antes ≤ después; `relacion`: el padre no ocurre más de τ = 30 s después del hijo |
| Conclusión sustentada | `primaria` = puesto 1 del ranking y existe la afirmación de tipo primaria |

5. **Congelamiento**: `config/prompt_llm_congelado.json` con la huella del prompt, el modelo, la temperatura y la
   semilla. Se registra antes de generar cualquier explicación de evaluación.

## Datos y reglas

- Desarrollo del prompt: solo trazas de **desarrollo y piloto** (incluido P12). Las del lote 1 sirven como ejemplos
  en la presentación; las del lote 2 se usan solo después de congelar el prompt.
- Solo seudónimos. Nada de nombres reales, IP, objeto gestionado ni topología. Las trazas y salidas quedan en
  `reports/llm/` (no se versionan).
- Evaluación (febrero, S5): los expertos califican unas 20 explicaciones de episodios confirmados del lote 2 con la
  ficha de trazas; se informa además el acuerdo entre el verificador automático y los expertos.

## Cronograma

| Fecha | Actividad | Responsable |
|---|---|---|
| 24-dic | Exportar trazas de desarrollo (nb09 §14) y armar el prototipo (nb10) | Paul |
| 26 a 28-dic | Iterar el prompt con trazas de desarrollo (meta ≥ 80 % verificables) | Paul |
| 29-dic | Congelar el prompt v1 y generar dos explicaciones de ejemplo (P12 y otro episodio de desarrollo) | Paul |
| 2-ene | Demostración en el simulacro (P12) | Paul |
| Feb, S5 | Explicaciones del lote 2 con el prompt congelado y evaluación por expertos | Paul, Christian |
