"""Simulación de la potencia de la regla completa de HE6 (plan de tesis, Anexo F, F.3).

Regla: McNemar exacto bilateral a α = 0,025 (primer paso de Holm con dos hipótesis), límite inferior del IC 95 %
de la diferencia pareada > 0 y diferencia observada ≥ 0,15. Proporciones discordantes p10 = 0,25 y p01 = 0,05.
(1) pares independientes: reproduce la última columna de la Tabla de potencia (semilla 42, 4 000 repeticiones);
(2) variante con conglomerados: estructura del lote 1 con probables (44 episodios en 43 conglomerados: uno de dos
    episodios con resultados idénticos y 42 de uno) y error estándar robusto por conglomerados.
Uso: python tools/potencia_he6.py"""
import numpy as np
from scipy.stats import binomtest

P_DISC = [0.25, 0.05, 0.70]          # solo T3+ acierta, solo el comparador acierta, concuerdan


def regla(b, c, n, ee, alfa):
    if b + c == 0:
        return False
    d = (b - c) / n
    return binomtest(b, b + c, 0.5).pvalue < alfa and d - 1.96 * ee > 0 and d >= 0.15


def potencia(n, rng, R=4000, alfa=0.025):
    """Igual que el código del Anexo F: un solo generador (semilla 42) recorre las filas en orden."""
    ok = 0
    for _ in range(R):
        b, c, _ = rng.multinomial(n, P_DISC)
        ee = np.sqrt((b + c) / n**2 - (b - c)**2 / n**3)
        ok += regla(b, c, n, ee, alfa)
    return ok / R


def potencia_conglomerados(tamanos, R=4000, alfa=0.025, semilla=42):
    """tamanos: número de episodios de cada conglomerado; todos los episodios de un conglomerado tienen el mismo resultado."""
    rng = np.random.default_rng(semilla)
    m = np.asarray(tamanos)
    n, G = m.sum(), len(m)
    ok = 0
    for _ in range(R):
        tipo = rng.choice(3, size=G, p=P_DISC)        # 0 = solo T3+, 1 = solo comparador, 2 = concuerdan
        y = np.where(tipo == 0, 1, np.where(tipo == 1, -1, 0)) * m   # suma de diferencias por conglomerado
        b, c = int(m[tipo == 0].sum()), int(m[tipo == 1].sum())
        d = y.sum() / n
        ee = np.sqrt(G / (G - 1) * np.sum((y - d * m) ** 2)) / n
        ok += regla(b, c, n, ee, alfa)
    return ok / R


if __name__ == "__main__":
    rng = np.random.default_rng(42)
    for n in (30, 44, 60, 80, 100, 120):
        print("independientes", n, round(potencia(n, rng), 2))
    lote1 = [2] + [1] * 42
    print("conglomerados (44 episodios en 43)", round(potencia_conglomerados(lote1), 2),
          "| independientes con el mismo generador", round(potencia_conglomerados([1] * 44), 2))
