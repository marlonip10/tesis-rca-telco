# Pasos del 23 y 24 de diciembre · PowerShell

Todos los comandos se ejecutan en **PowerShell**, desde la **raíz del repositorio**, en la rama **v0.3** y con el
entorno de Python del proyecto activado:

- Repositorio: `C:\Users\MARLON\OneDrive\MAESTRIA IA\Tesis02\Tesis\tesis-rca-telco`
- Entrega descomprimida: `C:\Users\MARLON\OneDrive\MAESTRIA IA\Tesis02\Tesis\entrega_23dic`

Las rutas tienen espacios («MAESTRIA IA»), por eso van **siempre entre comillas**.

**Cada vez que abras una PowerShell nueva**, activa primero el entorno virtual del proyecto (el mismo que usa
VS Code para los cuadernos). Si no lo activas, sale `No module named 'networkx'`:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass     # solo para esta ventana; evita el bloqueo de scripts
C:\Entornos_PY\venv_tesis_rca\Scripts\Activate.ps1
```

**Debe salir:** el indicador cambia a `(venv_tesis_rca) PS C:\...>`. Si cierras la ventana, hay que activarlo otra vez.
En cada paso se indica **qué debe salir**. Si sale otra cosa, detente y avísame con la salida completa.

**Reglas vigentes**
- Nunca `git add .`.
- Nada nuevo en `src\`: cambia la huella del código congelado, e1af9d7f3983b9bb.
- No abrir ni modificar `reports\prueba\adjudicacion_prueba_final.xlsx`.
- Ningún método se ejecuta sobre el lote 2 antes de congelar la enmienda y de cerrar la verdad de cada tanda.
- Los archivos `INTERNO_*`, `reports\llm\` y `data\` no se suben ni se comparten.

**Aviso · OneDrive.** El repositorio está dentro de OneDrive, así que todo lo que hay en él, incluidos `data\`,
`reports\` y los archivos `PRIVADO_*` e `INTERNO_*`, se sincroniza con la nube aunque Git lo ignore. Antes de
seguir, confirma con el grupo si eso está permitido por la carta de autorización (los datos se procesan solo en la
máquina autorizada). Si no lo está, hay que pausar la sincronización o mover el repositorio a una carpeta local
(por ejemplo `C:\repos\tesis-rca-telco`). Además, si OneDrive bloquea un archivo mientras Git o Python escriben,
puede salir `Permission denied`: pausa la sincronización y repite el comando.

---

## MIÉRCOLES 23-DIC · Marlon

### Paso 0. Activar el entorno, ubicarse y comprobar el punto de partida

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
C:\Entornos_PY\venv_tesis_rca\Scripts\Activate.ps1
(Get-Command python).Source
python -c "import networkx, pandas, nbformat, openpyxl; print('entorno OK')"
cd "C:\Users\MARLON\OneDrive\MAESTRIA IA\Tesis02\Tesis\tesis-rca-telco"
git checkout v0.3
git pull origin v0.3
git log --oneline -1
git status --short src
python -c "from src.episodios import estado_protocolo; e = estado_protocolo('.'); print(e.get('codigo_sin_cambios'), e.get('huella_codigo'))"
```

**Debe salir:**
- `(Get-Command python).Source`: `C:\Entornos_PY\venv_tesis_rca\Scripts\python.exe`.
- `entorno OK`.
- `git checkout`: líneas `M` de archivos que ya tenías modificados (los notebooks 08 y 09 guardados con salidas,
  `results\...`). Es normal: esos archivos **no** se agregan en el paso 5.
- `git log`: el último commit es `9812629` (preetiquetar_prueba.py) o uno posterior tuyo.
- `git status --short src`: **nada** (ninguna línea).
- El comando de Python: `True e1af9d7f3983b9bb`.

### Paso 1. Respaldar el nb09 que guardaste con salidas

El paso 4 regenera el nb09 sin salidas, así que primero se respalda:

```powershell
Copy-Item notebooks\09_evaluacion_prueba.ipynb notebooks\09_evaluacion_prueba_v3.ejecutado.ipynb
git check-ignore notebooks\09_evaluacion_prueba_v3.ejecutado.ipynb
```

**Debe salir:** `notebooks\09_evaluacion_prueba_v3.ejecutado.ipynb` (o la misma ruta con `/`). Eso confirma que
el respaldo está ignorado y no se subirá.

### Paso 2. Copiar la entrega al repositorio

La entrega ya está descomprimida. Según cómo la extrajo Windows, puede haber quedado una carpeta dentro de otra
(`entrega_23dic\entrega_23dic`); la segunda línea lo detecta sola:

```powershell
$E = "C:\Users\MARLON\OneDrive\MAESTRIA IA\Tesis02\Tesis\entrega_23dic"
if (Test-Path "$E\entrega_23dic") { $E = "$E\entrega_23dic" }
Test-Path "$E\enmienda_v04\motor_v04.py"
```

**Debe salir:** `True`. Si sale `False`, ejecuta `Get-ChildItem "C:\Users\MARLON\OneDrive\MAESTRIA IA\Tesis02\Tesis"` y envíame la lista.

```powershell
Copy-Item -Recurse -Force "$E\enmienda_v04" .
Copy-Item -Force "$E\tools\congelar_enmienda_v04.py", "$E\tools\verificaciones.py", "$E\tools\llm_interfaz.py" tools\
Copy-Item -Force "$E\tools_build_nb09_v4.py", "$E\tools_build_nb10.py" .
Copy-Item -Force "$E\docs\interfaz_llm.md", "$E\docs\enmienda_v04_motivacion.md" docs\
Copy-Item -Force "$E\PASOS_23_y_24_dic.md" docs\
git status --short src
python -c "from enmienda_v04.congelar import huella_enmienda; print(huella_enmienda('.'))"
python -c "import tools.verificaciones, tools.llm_interfaz, enmienda_v04.motor_v04; print('importa bien')"
```

**Debe salir:**
- `git status --short src`: **nada**. Si aparece algo, no sigas.
- Huella de la enmienda: `265f524ee019a657`.
- `importa bien`.

### Paso 3. Agregar las excepciones al .gitignore

Como `*.json` está ignorado, sin esta excepción el registro del congelamiento de mañana no se podría subir.
Las reglas se agregan **al final** del archivo, para que tengan prioridad:

```powershell
Add-Content -Path .gitignore -Value @(
  "",
  "# --- v0.4 (23-dic-2026): registros de congelamiento que SI se versionan; salidas internas que NO ---",
  "!config/enmienda_v04.json",
  "!config/prompt_llm_congelado.json",
  "reports/verificaciones/",
  "reports/llm/"
)
Get-Content .gitignore -Tail 6
git check-ignore config/enmienda_v04.json
git check-ignore reports/llm/traza_P12.json
git check-ignore reports/verificaciones/INTERNO_HE2_auditoria.xlsx
```

**Debe salir:**
- `Get-Content`: las 5 líneas nuevas (más la línea en blanco).
- `git check-ignore config/enmienda_v04.json`: **nada**. Eso significa que no está ignorado y se podrá subir.
- Las otras dos rutas: se imprimen tal cual. Eso significa que están ignoradas.

### Paso 4. Regenerar los notebooks (sin salidas)

```powershell
python tools_build_nb09_v4.py
python tools_build_nb10.py
```

**Debe salir:** `ok 42 celdas` y luego `ok 11 celdas`.

### Paso 5. Commit y push ANTES de ejecutar nada

Así los notebooks se suben sin salidas, y queda registrada la hora a la que se escribió el código v0.4:

```powershell
git add .gitignore `
        enmienda_v04/__init__.py enmienda_v04/motor_v04.py enmienda_v04/congelar.py `
        tools/congelar_enmienda_v04.py tools/verificaciones.py tools/llm_interfaz.py `
        tools_build_nb09_v4.py tools_build_nb10.py `
        notebooks/09_evaluacion_prueba.ipynb notebooks/10_interfaz_llm.ipynb `
        docs/interfaz_llm.md docs/enmienda_v04_motivacion.md docs/PASOS_23_y_24_dic.md
git status --short
```

**Debe salir:** exactamente estas **14 líneas** con `A` o `M` en la primera columna, y ninguna otra en esa columna:

```
M  .gitignore
A  docs/PASOS_23_y_24_dic.md
A  docs/enmienda_v04_motivacion.md
A  docs/interfaz_llm.md
A  enmienda_v04/__init__.py
A  enmienda_v04/congelar.py
A  enmienda_v04/motor_v04.py
M  notebooks/09_evaluacion_prueba.ipynb
A  notebooks/10_interfaz_llm.ipynb
A  tools/congelar_enmienda_v04.py
A  tools/llm_interfaz.py
A  tools/verificaciones.py
A  tools_build_nb09_v4.py
A  tools_build_nb10.py
```

Pueden aparecer otras líneas con `??` o con ` M` (la `M` en la segunda columna). Son archivos que **no** se
agregaron y se dejan así. Si aparece algo de `data/`, `reports/`, un `.xlsx` o un `.json` con `A` en la primera
columna, quítalo con `git restore --staged <archivo>`.

Comprueba que los notebooks van sin salidas:

```powershell
python -c "import nbformat as n; [print(f, sum(len(c.get('outputs', [])) for c in n.read(f, 4).cells if c.cell_type == 'code')) for f in ['notebooks/09_evaluacion_prueba.ipynb', 'notebooks/10_interfaz_llm.ipynb']]"
```

**Debe salir:** las dos rutas, cada una con `0`.

```powershell
git commit -m "v0.4 propuesta (fuera de src), instrumentos HE1-HE5, trazas e interfaz LLM; nb09 v4 y nb10"
git push origin v0.3
git log --oneline -1
```

**Debe salir:**
- `git commit`: `14 files changed`.
- `git push`: termina con una línea de la forma `9812629..xxxxxxx  v0.3 -> v0.3`.
- Anota el hash del commit que muestra `git log`.

### Paso 6. Ejecutar el nb09 completo

La salida se escribe en una **copia** `*.ejecutado.ipynb`, que está ignorada. El notebook versionado queda limpio.
Primero comprueba si el entorno tiene `nbconvert`:

```powershell
python -m jupyter nbconvert --version
```

- Si sale un número de versión (por ejemplo `7.16.4`), usa la **opción A**.
- Si sale `No module named jupyter` o un error, usa la **opción B** (VS Code). No instales nada en el entorno.

**Opción A · PowerShell**

```powershell
python -m jupyter nbconvert --to notebook --execute notebooks\09_evaluacion_prueba.ipynb `
        --output 09_evaluacion_prueba.ejecutado.ipynb --ExecutePreprocessor.timeout=3600
```

**Debe salir** (al final): `[NbConvertApp] Writing ... to notebooks\09_evaluacion_prueba.ejecutado.ipynb`.
Puede tardar varios minutos. Si en cambio termina con `CellExecutionError`, copia el bloque del error y envíamelo.

**Opción B · VS Code**

1. Abre `notebooks\09_evaluacion_prueba.ipynb` en VS Code. Comprueba que el kernel (arriba a la derecha) sea `venv_tesis_rca`.
2. Pulsa **Restart** y luego **Run All**. Espera a que todas las celdas terminen sin error.
3. **No pulses Ctrl+S.** Usa **Archivo → Guardar como…** con el nombre `09_evaluacion_prueba.ejecutado.ipynb`, en
   la misma carpeta `notebooks`.
4. Cierra la pestaña del notebook original sin guardar. Si VS Code pregunta, elige **No guardar**.
5. Comprueba que el versionado sigue sin salidas. Debe salir `0`:

```powershell
python -c "import nbformat as n; print(sum(len(c.get('outputs', [])) for c in n.read('notebooks/09_evaluacion_prueba.ipynb', 4).cells if c.cell_type == 'code'))"
```

Si sale un número mayor que 0, se guardó encima. En ese caso, ejecuta `python tools_build_nb09_v4.py`, que lo
regenera igual al del commit.

### Paso 7. Revisar las salidas clave del nb09

```powershell
$N = "notebooks\09_evaluacion_prueba.ejecutado.ipynb"
Select-String -Path $N -Encoding UTF8 -Pattern "codigo_sin_cambios", "Se reproducen exactamente", "verdad cerrada el", "Fallos de Top-1", "HE2 ", "HE3 ", "HE1 ", "HE5 ", "trazas en reports", "enmienda v0.4 no" | ForEach-Object { $_.Line.Trim() }
```

**Debe salir**, una vez cada una (el orden y el formato JSON pueden variar):

| Texto que debe aparecer | Qué confirma |
|---|---|
| `'codigo_sin_cambios': True` y `e1af9d7f3983b9bb` | El código congelado no cambió (sección 1) |
| `prueba: verdad cerrada el ... · huella 0be4ed80b5a1928b · sin cambios` | La verdad del lote 1 sigue intacta (sección 2) |
| `✓ Se reproducen exactamente los episodios entregados a los expertos.` | Episodios idénticos a los etiquetados (sección 3) |
| `Fallos de Top-1 del método principal: 9 de 18 episodios confirmados` | Mismos resultados que el 22-dic |
| `HE2 · INTERNO_HE2_auditoria.xlsx · 300 eventos únicos + 300 filas de la concatenación` | Planilla HE2 (sección 13) |
| `HE3 · INTERNO_HE3_dependencias.xlsx · 60 sitios + reserva para reposición` | Planilla HE3 |
| `HE1 · INTERNO_HE1_validacion.xlsx · esquema, ficha de etiquetado y ficha de trazas` | Planilla HE1 |
| `HE5 · INTERNO_HE5_trazas_lote1.xlsx · 18 trazas de confirmados del lote 1` | Planilla HE5 |
| `14 trazas en reports/llm: P12, D02, D03, …` | Trazas para la interfaz (sección 14) |
| `La enmienda v0.4 no está congelada: no se ejecuta.` | La v0.4 **no** se evaluó (sección 15) |

Si aparece `Ya existe, no se sobrescribe` en lugar de una línea HE, no es un error: la planilla ya estaba generada.
Si aparece `⚠ El episodio de P12 no está en el desarrollo reconstruido`, avísame.

Comprueba también los archivos generados:

```powershell
Get-ChildItem reports\verificaciones | Select-Object Name, Length
(Get-ChildItem reports\llm\traza_*.json).Count
Get-ChildItem results\prueba | Select-Object Name, LastWriteTime
python -c "import pandas as pd; f = 'reports/verificaciones/INTERNO_HE2_auditoria.xlsx'; [print(h, pd.read_excel(f, sheet_name=h).shape) for h in ['Salida', 'Concatenacion']]; f = 'reports/verificaciones/INTERNO_HE3_dependencias.xlsx'; d = pd.read_excel(f); print('HE3', d['uso'].value_counts().to_dict(), d['estrato'].nunique(), 'estratos')"
git status --short
```

**Debe salir:**
- `reports\verificaciones`: 4 archivos `INTERNO_HE1_validacion.xlsx`, `INTERNO_HE2_auditoria.xlsx`, `INTERNO_HE3_dependencias.xlsx` e `INTERNO_HE5_trazas_lote1.xlsx`.
- Número de trazas: `14`.
- `results\prueba`: los CSV de métricas con la hora de hoy. Son los mismos números del 22-dic.
- HE2: `Salida (300, 18)` y `Concatenacion (300, 13)`. Puede haber menos filas solo si un gestor tiene menos eventos que su cuota.
- HE3: `{'muestra': 60, 'reserva': 25} 5 estratos`. Con un estrato que tenga pocos sitios, la reserva puede ser menor.
- `git status`: **ningún** archivo de `reports/`, `data/` ni `notebooks/*.ejecutado.ipynb`. Los `results/prueba/*.csv`
  pueden aparecer como `M` (modificados): son los agregados del lote 1 con los mismos valores, y no hace falta subirlos hoy.

### Paso 8. Iniciar la auditoría HE2

```powershell
Start-Process reports\verificaciones\INTERNO_HE2_auditoria.xlsx
```

- Lee primero la hoja «Instrucciones».
- En «Salida» (eventos únicos) llenas las columnas amarillas `repeticion_indebida`, `fusion_erronea`, `ilegible` y `evidencia_auditor`.
- En «Concatenacion» llenas `repeticion_indebida`, `ilegible` y `evidencia_auditor`.
- Las columnas `sugerencia_*` y `ya_aparece_antes_misma_ocurrencia` son ayudas automáticas: la decisión es tuya.
- Se termina el 28-dic.
- Guarda con el mismo nombre. No se sube.

### Paso 9. Enviar las trazas a Paul

```powershell
New-Item -ItemType Directory -Force C:\temp | Out-Null      # carpeta local, FUERA de OneDrive
Compress-Archive -Path reports\llm\traza_*.json -DestinationPath C:\temp\trazas_desarrollo_23dic.zip -Force
(Get-Item C:\temp\trazas_desarrollo_23dic.zip).Length
```

**Debe salir:** el tamaño en bytes, unas decenas de kB. Envía el zip **solo por el canal interno** a la máquina
autorizada. Son JSON seudonimizados (E-xxxx, S-xxx), sin nombres reales ni IP, pero no son públicos.

---

## JUEVES 24-DIC

### Mañana · el grupo aprueba la v0.4

Se revisa `docs\enmienda_v04_motivacion.md`. Si el grupo cambia algo, se modifica `enmienda_v04\motor_v04.py`
**antes** de congelar, y se hace commit de ese cambio. En ese caso la huella del paso 10 ya no será
`265f524ee019a657`: eso es esperado.

### Paso 10 · Marlon · congelar la enmienda (ANTES de generar L2a)

```powershell
git status --short src enmienda_v04
python tools/congelar_enmienda_v04.py
```

**Debe salir:**
- `git status`: **nada**. El código de la enmienda debe estar ya subido, tal como se aprobó.
- El script imprime:
  ```
  Enmienda v0.4 congelada el 2026-12-24T..:..:.. · huella de la enmienda: 265f524ee019a657 · huella del código congelado: e1af9d7f3983b9bb
  Haga commit de config/enmienda_v04.json (con la excepción en .gitignore), ANTES de generar la tanda L2a.
  ```

**Errores posibles:**
- `FileExistsError: La enmienda ya está congelada`: ya se ejecutó antes. No lo borres; avísame.
- `RuntimeError: src/ cambió desde el congelamiento`: algo modificó `src\`. No sigas; avísame.

Comprueba el estado:

```powershell
python -c "from enmienda_v04.congelar import estado_enmienda; e = estado_enmienda('.'); print(e['congelada'], e['enmienda_sin_cambios'], e['huella_enmienda'], e['huella_codigo_congelado'])"
```

**Debe salir:** `True True 265f524ee019a657 e1af9d7f3983b9bb`.

### Paso 11 · Marlon · subir el registro del congelamiento

```powershell
git add config/enmienda_v04.json
git status --short
git commit -m "Congela la enmienda v0.4 y las reglas del plan v05 (antes de L2a)"
git push origin v0.3
git log --date=iso --format="%h | %ad | %s" -2
```

**Debe salir:**
- `git status`: `A  config/enmienda_v04.json` como única línea con `A`.
- `git commit`: `1 file changed`.
- `git log`: el commit del congelamiento con la fecha y la hora del 24-dic, encima del commit del 23-dic.

La hora de ese commit es la prueba de que la enmienda quedó registrada antes de etiquetar el lote 2.

### Paso 12 · Marlon · recién ahora, generar la tanda L2a

Ejecuta el nb08, sección 13, como está previsto. Entrega las planillas a los expertos con la aclaración del reloj.
Después del paso 11, la sección 15 del nb09 mostrará
`Sin episodios del lote 2 con verdad cerrada: la v0.4 no se evalúa`. Es lo correcto hasta que se cierre la verdad de L2a (29-dic).

### Paso 13 · Paul · prototipo de la interfaz en la máquina autorizada con GPU

```powershell
nvidia-smi                                   # memoria de la GPU disponible
ollama --version                             # si no existe: instalar Ollama para Windows y abrir otra PowerShell
ollama pull qwen2.5:14b-instruct             # unos 9 GB; con menos de 12 GB de VRAM usar uno de 7-8 B (p. ej. qwen2.5:7b-instruct)
ollama list
Invoke-RestMethod -Uri http://localhost:11434/v1/models | ConvertTo-Json -Depth 4
```

**Debe salir:**
- `nvidia-smi`: la GPU con su memoria total.
- `ollama list`: el modelo descargado.
- `Invoke-RestMethod`: un JSON cuya lista `data` incluye `qwen2.5:14b-instruct`.

Luego, en el repositorio (clonado o actualizado con `git pull origin v0.3`) **de esa misma máquina**:

```powershell
New-Item -ItemType Directory -Force reports\llm | Out-Null
Expand-Archive -Path C:\temp\trazas_desarrollo_23dic.zip -DestinationPath reports\llm -Force
(Get-ChildItem reports\llm\traza_*.json).Count
$env:LLM_URL = "http://localhost:11434/v1/chat/completions"
$env:LLM_MODELO = "qwen2.5:14b-instruct"
python -m jupyter nbconvert --to notebook --execute notebooks\10_interfaz_llm.ipynb `
        --output 10_interfaz_llm.ejecutado.ipynb --allow-errors --ExecutePreprocessor.timeout=3600
Select-String -Path notebooks\10_interfaz_llm.ejecutado.ipynb -Encoding UTF8 -Pattern "trazas:", "Verificables:", "no respondi", "Huella actual" | ForEach-Object { $_.Line.Trim() }
```

**Debe salir:**
- Número de trazas: `14`.
- `14 trazas: D02, D03, …, D14, P12 | prompt v0-desarrollo · huella 91a4da1c2f96c939`.
- `Verificables: X de Y explicaciones (abstenciones: Z)`. Es la línea base del prompt v0; la meta es ≥ 80 %.
- `No se congela (CONGELAR = False). Huella actual: 91a4da1c2f96c939`.
- Si aparece `el modelo no respondió (URLError ...)`, el servidor de Ollama no está activo: ejecuta `ollama serve` en otra ventana y repite.

Las salidas quedan en `reports\llm\salidas\` (no se suben). Del 26 al 28-dic Paul itera el prompt en
`tools\llm_interfaz.py`:
- Sube `VERSION_PROMPT` en cada cambio y vuelve a ejecutar el comando `jupyter nbconvert` de arriba.
- La huella cambia con cada versión.
- El 29-dic, con el visto bueno del grupo, pone `CONGELAR = True` en la sección 4, ejecuta una sola vez y luego:
  `git add config/prompt_llm_congelado.json tools/llm_interfaz.py` → commit → push.

### Paso 14 · Christian

- Enviar el correo a la Gerencia de Operaciones (borrador ya entregado).
- Coordinar la sesión del NOC del 26 al 28-dic. Marlon le pasa por el canal interno `INTERNO_HE1_validacion.xlsx`,
  `INTERNO_HE3_dependencias.xlsx` (para Paul y un experto) e `INTERNO_HE5_trazas_lote1.xlsx`.
- Estos archivos se llenan en la máquina autorizada y no salen de ella.

---

## Resumen de huellas y hashes que deben coincidir

| Qué | Valor esperado |
|---|---|
| Código congelado (`src\`) | `e1af9d7f3983b9bb` |
| Verdad del lote 1 | `0be4ed80b5a1928b` |
| Enmienda v0.4 (`enmienda_v04\`, si no se cambia el 24-dic) | `265f524ee019a657` |
| Prompt v0 de desarrollo (`tools\llm_interfaz.py`) | `91a4da1c2f96c939` (cambia con cada versión del prompt) |
