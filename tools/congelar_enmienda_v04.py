"""Congela la enmienda v0.4 y las reglas registradas en el plan v05 (ejecutar UNA vez, el 24-dic-2026, desde la raíz
del repositorio y ANTES de generar las planillas de la tanda L2a y de correr cualquier método sobre el lote 2):

    python tools/congelar_enmienda_v04.py

Escribe config/enmienda_v04.json (sin datos del operador; se versiona)."""
import json, os, sys
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from enmienda_v04.congelar import congelar_enmienda
from enmienda_v04.motor_v04 import GESTION_EXTRA, PROTOCOLO

CONTENIDO = {
    "version": "v0.4",
    "registrada_en": "Plan de tesis v05 (22-dic-2026) y v06 (27-dic-2026), Tabla de versiones del protocolo; congelamiento programado el 28-dic-2026, antes de generar la tanda L2a",
    "alcance": ("Análisis secundario preespecificado. Se evalúa solo en el lote 2, frente a la línea base (LB) y a T3+, "
                "con McNemar exacto e IC por conglomerados; no integra la familia confirmatoria (HE6, HE4)."),
    "motivacion": ("Análisis de errores del lote 1: 9 fallos de T3+ en 18 confirmados; 7 proponen una consecuencia "
                   "posterior a la primaria y 2 una alarma anterior en paquetes con mezcla de fallas."),
    "componentes": {
        "C1_gestion_ampliada": f"Se agregan a los eventos de gestión: {', '.join(GESTION_EXTRA)}.",
        "C2_protocolo": f"Cambios de estado de protocolo como consecuencia (factor 0,1): {', '.join(PROTOCOLO)}.",
        "C3_intervalo_real": "Tolerancia de cada pérdida de conectividad = intervalo real desde la captura completa anterior (mínimo 900 s).",
        "C4_regla_a": "Dentro del equipo propuesto en primer lugar, primero su alarma más temprana que no sea de gestión ni de protocolo.",
    },
    "parametros": {"tau": 30.0, "gamma": 0.7, "max_saltos": 8, "direccional": True, "penalizacion": 0.1,
                   "tolerancia_minima_s": 900.0, "entrenamiento": "solo desarrollo (mismas capturas que T3+)"},
    "ablacion": "Se informa v0.4 completa y sin cada componente (C1 a C4), solo en el lote 2.",
    "reglas_registradas": {
        "prueba_confirmatoria": "McNemar exacto bilateral con Holm sobre HE6 y HE4 (preespecificada el 1-dic y en el código congelado). Obuchowski solo como sensibilidad.",
        "contraste_unico": "HE6 y HE4 se contrastan una sola vez cada una, sobre todos los episodios confirmados de los escenarios elegibles de la prueba completa (lote 1 + lote 2); familia de dos hipótesis con Holm. Los resultados por escenario y por lote son descriptivos.",
        "criterio_HE4": "Diferencia de Top-1 (T3+ − MT) > 0, p de McNemar ajustado por Holm < 0,05 y límite inferior del IC 95 % por bootstrap por conglomerados > 0. Si la prueba y el intervalo discrepan: «no concluyente por dependencia».",
        "criterio_HE6": "Diferencia observada (T3+ − LB) >= 15 puntos, límite inferior del IC 95 % por conglomerados > 0 y p de McNemar ajustado por Holm < 0,05. Si la prueba y el intervalo discrepan: «no concluyente por dependencia».",
        "pares_discordantes": "Con menos de 7 pares discordantes el resultado se declara «no concluyente» (umbral conservador del protocolo; con 6 en una dirección, p = 0,03125, solo alcanzable en el segundo paso de Holm).",
        "ic_exacto_pareado": "Clopper–Pearson al 95 % para b / (b + c), con el episodio confirmado como unidad; complementario al IC por conglomerados, no decide. Se informan b, c y el número y tamaño de los conglomerados, por lote.",
        "alcance_por_escenario": "La conclusión confirmatoria se limita a los escenarios con al menos 10 episodios confirmados en el conjunto de prueba; los demás se informan de forma descriptiva. Regla fijada el 22-dic-2026, después de conocer la composición del lote 1 (declarada).",
        "revision_lote2": "Se mantiene el preetiquetado de control como alerta, resuelta por el coordinador (tasa de discrepancias de auditoría). Una muestra al azar del 20 % de los paquetes de un solo experto (semilla 42) la etiqueta además el otro experto, a ciegas (sin la etiqueta previa ni la alerta), y se informa como acuerdo entre expertos.",
        "proporcion_sin_falla": "Numerador: episodios sin falla adjudicable; denominador: todos los episodios reconstruidos de la tanda; indeterminados y primaria fuera de captura en el denominador, no en el numerador, informados aparte (sensibilidad sin ellos); IC 95 % de Wilson por tanda.",
        "sensibilidad_intervalo_real": "T3+ congelado con la tolerancia de cada pérdida de conectividad igual al intervalo real desde la captura completa anterior (mínimo 900 s); en el lote 1 y en cada tanda del lote 2; se guardan parámetros, fecha, huella del código y trazas, y se informa la diferencia frente al intervalo fijo.",
        "sensibilidades": ["confirmados y probables", "evaluación con la primera captura", "τ = 360 s para alarmas de gestión",
                           "sin alarmas de gestión entre las candidatas", "episodios con y sin desfase de relojes",
                           "intervalo real de las pérdidas de conectividad", "paquetes con doble revisión",
                           "sin los paquetes revisados por alerta del preetiquetado (por lote)",
                           "sin episodios relacionados con desarrollo", "prueba de Obuchowski"],
        "falsas_detecciones": "Episodios sin falla adjudicable / episodios reconstruidos (no se usa la tasa sobre ventanas limpias).",
    },
}

if __name__ == "__main__":
    reg = congelar_enmienda(RAIZ, CONTENIDO)
    print("Enmienda v0.4 congelada el", reg["congelado"], "· huella de la enmienda:", reg["huella_enmienda"],
          "· huella del código congelado:", reg["huella_codigo_congelado"])
    print("Haga commit de config/enmienda_v04.json (con la excepción en .gitignore), ANTES de generar la tanda L2a.")
