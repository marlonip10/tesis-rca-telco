"""Genera notebooks/10_interfaz_llm.ipynb (prototipo de la interfaz con modelo de lenguaje local). Ejecutar desde la raíz."""
import nbformat as nbf

C = []
md = lambda s: C.append(nbf.v4.new_markdown_cell(s))
code = lambda s: C.append(nbf.v4.new_code_cell(s))

md("""# 10 · Interfaz con modelo de lenguaje local (prototipo)

Redacta en español la explicación de una traza del motor T3+ y la **verifica automáticamente** contra la traza
(criterios de HE5). El modelo no diagnostica: solo explica lo que la traza contiene y cita su evidencia.

- **Datos:** trazas seudonimizadas de **desarrollo** exportadas por la sección 14 del nb09 (`reports/llm/`, no se versiona).
  No se usan trazas del lote 2 hasta congelar el prompt.
- **Modelo:** local, en la máquina autorizada con GPU, servido con una API compatible con OpenAI (Ollama, llama.cpp,
  vLLM o LM Studio). Defina las variables de entorno `LLM_URL` y `LLM_MODELO` (no escriba direcciones internas en el notebook).
- **Congelamiento:** cuando el prompt esté listo (29-dic), se ejecuta la última celda **una sola vez**; desde entonces
  las explicaciones que evalúan los expertos se generan con ese prompt y su huella.
- Se publica **sin salidas** (Kernel → Restart & Clear Output antes de guardar para commit).""")

code("""import sys, os, json
from pathlib import Path
import pandas as pd
ROOT = Path.cwd()
if not (ROOT / "src").exists() and (ROOT.parent / "src").exists():
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))
from tools.llm_interfaz import construir_mensajes, llamar_modelo, verificar, huella_prompt, congelar_prompt, VERSION_PROMPT

# La dirección del servidor del modelo NO se escribe aquí (es interna): defínala como variable de entorno LLM_URL.
URL = os.environ.get("LLM_URL", "http://localhost:11434/v1/chat/completions")
MODELO = os.environ.get("LLM_MODELO", "qwen2.5:14b-instruct")   # el modelo instruct instalado en la máquina con GPU
TEMPERATURA, SEMILLA = 0.0, 42
LLM = ROOT / "reports" / "llm"
SAL = LLM / "salidas"
SAL.mkdir(parents=True, exist_ok=True)
trazas = {p.stem.replace("traza_", ""): json.load(open(p, encoding="utf-8")) for p in sorted(LLM.glob("traza_*.json"))}
assert all(t["conjunto"] == "desarrollo" for t in trazas.values()), "Solo trazas de desarrollo en esta etapa"
print(len(trazas), "trazas:", ", ".join(trazas), "| prompt", VERSION_PROMPT, "· huella", huella_prompt())""")

md("## 1. Qué recibe el modelo (una traza)")
code("""ej = "P12" if "P12" in trazas else next(iter(trazas))
for m in construir_mensajes(trazas[ej]):
    print(f"--- {m['role']} ---\\n{m['content']}\\n")""")

md("## 2. Generar y verificar las explicaciones de desarrollo")
code("""filas = []
for nombre, t in trazas.items():
    try:
        resp = llamar_modelo(construir_mensajes(t), url=URL, modelo=MODELO, temperatura=TEMPERATURA, semilla=SEMILLA)
    except Exception as e:
        print(f"{nombre}: el modelo no respondió ({type(e).__name__}: {str(e)[:120]})")
        continue
    v = verificar(t, resp)
    (SAL / f"{nombre}_{huella_prompt()}.json").write_text(
        json.dumps({"episodio": nombre, "huella_prompt": huella_prompt(), "modelo": MODELO, "respuesta": resp,
                    "verificacion": v}, ensure_ascii=False, indent=1), encoding="utf-8")
    filas.append({"episodio": nombre, "verificable": v["verificable"], "abstencion": v["abstencion"],
                  **{k: v[k] for k in ("elementos_recuperables", "relaciones_existentes", "secuencia_consistente",
                                       "conclusion_sustentada")},
                  "fallos": "; ".join(f for lst in v["fallos"].values() for f in lst)[:300]})
res = pd.DataFrame(filas)
display(res)
if len(res):
    ev = res[res["abstencion"] == False]
    print(f"Verificables: {int(ev['verificable'].sum())} de {len(ev)} explicaciones (abstenciones: {int(res['abstencion'].sum())})")""")
md("""> **Cómo iterar.** Si una explicación falla, lea el motivo en «fallos» y ajuste `SISTEMA` o `PLANTILLA_USUARIO` en
> `tools/llm_interfaz.py` (suba `VERSION_PROMPT`: v0.1, v0.2…). La huella cambia con cada ajuste y queda en el nombre de
> cada salida. Meta de desarrollo: ≥ 80 % verificables (el umbral de HE5).""")

md("## 3. Leer una explicación")
code("""nombre = ej
hay = sorted(SAL.glob(f"{nombre}_{huella_prompt()}.json"))
if not hay:
    raise SystemExit(f"Aún no hay explicación de {nombre} con el prompt actual: ejecute la sección 2 con el modelo activo.")
x = json.load(open(hay[-1], encoding="utf-8"))
try:
    r = json.loads(x["respuesta"])
    print(r.get("resumen", ""), "\\n")
    for a in r.get("afirmaciones", []):
        print(f"[{a.get('tipo')}] {a.get('texto')}")
except Exception:
    print(x["respuesta"])
print("\\nVerificación:", {k: x["verificacion"][k] for k in ("verificable", "elementos_recuperables", "relaciones_existentes",
                                                            "secuencia_consistente", "conclusion_sustentada")})""")

md("""## 4. Congelar el prompt (29-dic, una sola vez)

Escribe `config/prompt_llm_congelado.json` con la huella, el modelo, la temperatura y la semilla. Si ya existe, no se
sobrescribe. Cambie `CONGELAR` a `True` solo cuando el grupo lo apruebe.""")
code("""CONGELAR = False
if CONGELAR:
    print(congelar_prompt(str(ROOT), modelo=MODELO, temperatura=TEMPERATURA, semilla=SEMILLA))
else:
    print("No se congela (CONGELAR = False). Huella actual:", huella_prompt())""")

nb = nbf.v4.new_notebook()
nb["cells"] = C
nb["metadata"] = {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
                  "language_info": {"name": "python"}}
nbf.write(nb, "notebooks/10_interfaz_llm.ipynb")
print("ok", len(C), "celdas")
