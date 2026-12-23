"""Interfaz con un modelo de lenguaje LOCAL para redactar la explicación de una traza del motor (objetivo de HE5).

Principio: el modelo NO diagnostica. Solo redacta, en español, lo que la traza ya contiene, y cada afirmación cita los
elementos de la traza que la sustentan. Un verificador automático rechaza toda afirmación que no se pueda comprobar
contra la traza (elemento inexistente, relación que el motor no estimó, orden temporal invertido, conclusión distinta
del primer lugar del ranking). Si no hay base suficiente, el modelo debe abstenerse.

Datos: solo trazas SEUDONIMIZADAS (E-xxxx, S-xxx, ev01…); nunca nombres reales, IP ni objeto gestionado.
Modelo: local, en la máquina autorizada con GPU. Se llama por HTTP a un servidor compatible con la API de chat de
OpenAI (Ollama, llama.cpp server, vLLM, LM Studio). Sin dependencias externas: solo la biblioteca estándar.

Desarrollo: con trazas de DESARROLLO (sección 14 del nb09). Antes de generar las explicaciones que evaluarán los
expertos (lote 2, febrero), el prompt se congela con su huella (congelar_prompt) y ya no se modifica.
Este módulo vive en tools/ (fuera de src/) para no alterar la huella del protocolo congelado."""
import hashlib
import json
import os
import re
import urllib.request
from datetime import datetime

VERSION_PROMPT = "v0-desarrollo"

SISTEMA = """Eres un asistente que redacta, en español y para un operador de un centro de gestión de red (NOC), la
explicación de un diagnóstico YA CALCULADO por un motor de inferencia. No diagnosticas: solo explicas la traza que se te da.

Reglas obligatorias:
1. Usa únicamente los elementos de la traza: eventos (ev01, ev02…), equipos (E-xxxx), sitios (S-xxx), relaciones
   padre→hijo con su probabilidad y dependencias entre sitios. No inventes equipos, alarmas, causas físicas ni horas.
2. La alarma primaria propuesta es SIEMPRE el evento en el puesto 1 del ranking. No la cambies ni la discutas.
3. Cada afirmación lleva su evidencia: los identificadores de la traza que la sustentan.
4. Solo afirma que A causó o explica a B si existe la relación padre=A, hijo=B en la traza.
5. Solo afirma que A ocurrió antes que B si t_rel_s de A es menor o igual que el de B.
6. Solo afirma que un sitio depende de otro si esa dependencia está en la traza.
7. Si la traza no basta para explicar el ranking (por ejemplo, el primer lugar no explica a ningún otro evento y no hay
   dependencias), abstente: "abstencion": true y el motivo.
8. Responde SOLO con un objeto JSON válido, sin texto antes ni después, con esta forma:
{"resumen": "<2 a 4 oraciones para el operador>",
 "primaria": "<id del evento en el puesto 1>",
 "afirmaciones": [
   {"tipo": "primaria", "texto": "...", "evento": "ev.."},
   {"tipo": "relacion", "texto": "...", "padre": "ev..", "hijo": "ev.."},
   {"tipo": "tiempo", "texto": "...", "antes": "ev..", "despues": "ev.."},
   {"tipo": "dependencia", "texto": "...", "sitio": "S-...", "depende_de": "S-..."},
   {"tipo": "espontanea", "texto": "...", "evento": "ev.."}
 ],
 "abstencion": false, "motivo": ""}"""

PLANTILLA_USUARIO = """Traza del motor ({metodo}) para el episodio {episodio}.

Eventos (t_rel_s = segundos desde el primer evento; clase «gestion» = pérdida de gestión del equipo):
{eventos}

Ranking de primarias (puntaje = probabilidad espontánea × (1 + descendencia esperada)):
{ranking}

Relaciones estimadas padre → hijo (probabilidad de que el padre explique al hijo):
{relaciones}

Dependencias entre sitios (aguas arriba):
{dependencias}

Redacta la explicación siguiendo las reglas. Recuerda: JSON válido y nada más."""


# --------------------------------------------------------------------------------------------- prompt
def construir_mensajes(traza):
    ev = "\n".join(f"- {e['id']}: {e['alarma']} en {e['equipo']} (sitio {e['sitio'] or 's/d'}), t_rel_s={e['t_rel_s']}, "
                   f"clase={e['clase']}" for e in traza["eventos"])
    rk = "\n".join(f"{r['rank']}. {r['evento']} · puntaje {r['puntaje']} · p_espontanea {r['p_espontanea']} · "
                   f"descendencia {r['descendencia']}" for r in traza["ranking"])
    rel = "\n".join(f"- {r['padre']} → {r['hijo']} (p = {r['prob']})" for r in traza["relaciones"]) or "- (ninguna ≥ 0,2)"
    dep = "\n".join(f"- {d['sitio']} depende de {d['depende_de']}" for d in traza["dependencias"]) or "- (ninguna)"
    usuario = PLANTILLA_USUARIO.format(metodo=traza.get("metodo", "T3+"), episodio=traza["episodio"], eventos=ev,
                                       ranking=rk, relaciones=rel, dependencias=dep)
    return [{"role": "system", "content": SISTEMA}, {"role": "user", "content": usuario}]


def huella_prompt():
    """Huella de lo que define el comportamiento: texto del sistema + plantilla + versión (16 caracteres)."""
    return hashlib.sha1((VERSION_PROMPT + "\n" + SISTEMA + "\n" + PLANTILLA_USUARIO).encode("utf-8")).hexdigest()[:16]


def congelar_prompt(raiz, modelo, temperatura=0.0, semilla=42):
    """Registra el prompt congelado en config/prompt_llm_congelado.json. No sobrescribe."""
    ruta = os.path.join(raiz, "config", "prompt_llm_congelado.json")
    if os.path.exists(ruta):
        raise FileExistsError(f"El prompt ya está congelado: {ruta}. No se sobrescribe.")
    reg = {"congelado": datetime.now().isoformat(timespec="seconds"), "version": VERSION_PROMPT,
           "huella_prompt": huella_prompt(), "modelo": modelo, "temperatura": temperatura, "semilla": semilla,
           "regla": "Las explicaciones que evalúan los expertos (HE5 con interfaz, lote 2) se generan con este prompt."}
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=2)
    return reg


# --------------------------------------------------------------------------------------------- modelo local
def llamar_modelo(mensajes, url="http://localhost:11434/v1/chat/completions", modelo="qwen2.5:14b-instruct",
                  temperatura=0.0, semilla=42, timeout=300):
    """Llama a un servidor local compatible con la API de chat de OpenAI. Devuelve el texto de la respuesta."""
    cuerpo = json.dumps({"model": modelo, "messages": mensajes, "temperature": temperatura, "seed": semilla,
                         "response_format": {"type": "json_object"}}).encode("utf-8")
    req = urllib.request.Request(url, data=cuerpo, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))["choices"][0]["message"]["content"]


# --------------------------------------------------------------------------------------------- verificador
PATRON_IP = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
PATRON_ID = re.compile(r"\b(ev\d{2,3}|E-\d{4}|S-\d{3})\b")


def _json(texto):
    texto = texto.strip()
    if texto.startswith("```"):
        texto = re.sub(r"^```(?:json)?|```$", "", texto, flags=re.M).strip()
    return json.loads(texto)


def verificar(traza, respuesta):
    """Comprueba la explicación contra la traza. Devuelve dict con los cuatro criterios de HE5, la decisión y los fallos.
    Criterios: elementos recuperables, relaciones existentes, secuencia consistente, conclusión sustentada."""
    fallos = {"elementos": [], "relaciones": [], "secuencia": [], "conclusion": [], "formato": []}
    try:
        x = _json(respuesta) if isinstance(respuesta, str) else respuesta
    except Exception as e:
        fallos["formato"].append(f"no es JSON válido ({type(e).__name__})")
        return {"verificable": False, "abstencion": False, "fallos": fallos, **{k: False for k in
                ("elementos_recuperables", "relaciones_existentes", "secuencia_consistente", "conclusion_sustentada")}}
    ev = {e["id"]: e for e in traza["eventos"]}
    equipos = {e["equipo"] for e in traza["eventos"]}
    sitios = {e["sitio"] for e in traza["eventos"]} | {d["sitio"] for d in traza["dependencias"]} | \
             {d["depende_de"] for d in traza["dependencias"]}
    validos = set(ev) | equipos | sitios
    rel = {(r["padre"], r["hijo"]) for r in traza["relaciones"]}
    dep = {(d["sitio"], d["depende_de"]) for d in traza["dependencias"]}
    primero = traza["ranking"][0]["evento"] if traza["ranking"] else None

    if x.get("abstencion"):
        return {"verificable": None, "abstencion": True, "motivo": x.get("motivo", ""), "fallos": fallos,
                "elementos_recuperables": None, "relaciones_existentes": None, "secuencia_consistente": None,
                "conclusion_sustentada": None}

    textos = [str(x.get("resumen", ""))] + [str(a.get("texto", "")) for a in x.get("afirmaciones", [])]
    for t in textos:
        if PATRON_IP.search(t):
            fallos["elementos"].append("el texto contiene una dirección IP")
        for m in PATRON_ID.findall(t):
            if m not in validos:
                fallos["elementos"].append(f"menciona {m}, que no está en la traza")
    for a in x.get("afirmaciones", []):
        tipo = a.get("tipo")
        for campo in ("evento", "padre", "hijo", "antes", "despues"):
            if campo in a and a[campo] not in ev:
                fallos["elementos"].append(f"{tipo}: {campo}={a[campo]} no existe")
        if tipo == "relacion" and (a.get("padre"), a.get("hijo")) not in rel:
            fallos["relaciones"].append(f"relación {a.get('padre')} → {a.get('hijo')} no estimada por el motor")
        if tipo == "dependencia" and (a.get("sitio"), a.get("depende_de")) not in dep:
            fallos["relaciones"].append(f"dependencia {a.get('sitio')} → {a.get('depende_de')} no está en la traza")
        if tipo == "tiempo" and a.get("antes") in ev and a.get("despues") in ev:
            if ev[a["antes"]]["t_rel_s"] > ev[a["despues"]]["t_rel_s"]:
                fallos["secuencia"].append(f"{a['antes']} no ocurrió antes que {a['despues']}")
        if tipo == "relacion" and a.get("padre") in ev and a.get("hijo") in ev:
            # un padre puede ir hasta τ (30 s) después solo por el jitter: más que eso es secuencia inconsistente
            if ev[a["padre"]]["t_rel_s"] - ev[a["hijo"]]["t_rel_s"] > 30:
                fallos["secuencia"].append(f"el padre {a['padre']} ocurre más de 30 s después del hijo {a['hijo']}")
        if tipo == "primaria" and a.get("evento") != primero:
            fallos["conclusion"].append(f"la primaria afirmada ({a.get('evento')}) no es el puesto 1 ({primero})")
    if x.get("primaria") != primero:
        fallos["conclusion"].append(f"«primaria» = {x.get('primaria')}, pero el puesto 1 es {primero}")
    if not any(a.get("tipo") == "primaria" for a in x.get("afirmaciones", [])):
        fallos["conclusion"].append("no hay afirmación de tipo «primaria»")
    if not x.get("afirmaciones"):
        fallos["formato"].append("sin afirmaciones")

    crit = {"elementos_recuperables": not fallos["elementos"], "relaciones_existentes": not fallos["relaciones"],
            "secuencia_consistente": not fallos["secuencia"], "conclusion_sustentada": not fallos["conclusion"]}
    return {"verificable": all(crit.values()) and not fallos["formato"], "abstencion": False, "fallos": fallos, **crit}


def explicar(traza, **kw_modelo):
    """Prompt → modelo local → verificación. Devuelve dict con respuesta, verificación y huella del prompt."""
    respuesta = llamar_modelo(construir_mensajes(traza), **kw_modelo)
    return {"episodio": traza["episodio"], "huella_prompt": huella_prompt(), "respuesta": respuesta,
            "verificacion": verificar(traza, respuesta)}
