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
    "registrada_en": "Plan de tesis v05 (22-dic-2026), Tabla de versiones del protocolo",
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
        "criterio_HE4": "Diferencia de Top-1 > 0 y p ajustado < 0,05; con menos de 7 pares discordantes, «no concluyente»; con menos de 20 conglomerados, IC exacto pareado además del bootstrap.",
        "criterio_HE6": "Diferencia observada >= 15 puntos, límite inferior del IC 95 % por conglomerados > 0 y p ajustado < 0,05.",
        "alcance_por_escenario": "La conclusión confirmatoria se limita a los escenarios con al menos 10 episodios confirmados en el conjunto de prueba; los demás se informan de forma descriptiva.",
        "revision_lote2": "Se mantiene el preetiquetado de control como alerta y se agrega la revisión del coordinador de una muestra al azar del 20 % de los paquetes de un solo experto (semilla 42), con o sin alerta.",
        "sensibilidades": ["confirmados y probables", "evaluación con la primera captura", "τ = 360 s para alarmas de gestión",
                           "sin alarmas de gestión entre las candidatas", "episodios con y sin desfase de relojes",
                           "intervalo real de las pérdidas de conectividad", "paquetes con doble revisión",
                           "sin los 10 paquetes del lote 1 revisados por alerta del preetiquetado",
                           "sin episodios relacionados con desarrollo", "prueba de Obuchowski"],
        "falsas_detecciones": "Episodios sin falla adjudicable / episodios reconstruidos (no se usa la tasa sobre ventanas limpias).",
    },
}

if __name__ == "__main__":
    reg = congelar_enmienda(RAIZ, CONTENIDO)
    print("Enmienda v0.4 congelada el", reg["congelado"], "· huella de la enmienda:", reg["huella_enmienda"],
          "· huella del código congelado:", reg["huella_codigo_congelado"])
    print("Haga commit de config/enmienda_v04.json (con la excepción en .gitignore), ANTES de generar la tanda L2a.")
