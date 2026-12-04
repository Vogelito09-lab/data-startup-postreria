"""Mapa de calor de la matriz de riesgos de E4 (docs/E4-blindaje.md, sección 6).

    python scripts/figura_riesgos.py
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
# (riesgo, probabilidad, impacto): los mismos valores que la tabla del documento
RIESGOS = [("R1 envenenamiento", 2, 3), ("R2 fuga de datos", 2, 3), ("R3 deriva", 3, 2), ("R4 abuso del API", 2, 2),
           ("R5 llave filtrada", 2, 2), ("R6 imagen vulnerable", 3, 2), ("R7 credenciales AWS", 1, 3),
           ("R8 BD expuesta", 1, 3), ("R9 borrado", 2, 2), ("R10 gasto", 2, 2), ("R11 LFPDPPP", 1, 3)]

fig, ax = plt.subplots(figsize=(8, 5.6), dpi=150)
ax.imshow([[p * i for i in (1, 2, 3)] for p in (1, 2, 3)], cmap="YlOrRd", origin="lower", vmin=0, vmax=10,
          extent=(0.5, 3.5, 0.5, 3.5))
for i in (1, 2, 3):
    for p in (1, 2, 3):
        nombres = [n for n, pp, ii in RIESGOS if pp == p and ii == i]
        ax.text(i, p, "\n".join(nombres), ha="center", va="center", fontsize=8.5)
ax.set_xticks([1, 2, 3], ["1 bajo", "2 medio", "3 alto"])
ax.set_yticks([1, 2, 3], ["1 baja", "2 media", "3 alta"])
ax.set_xlabel("Impacto")
ax.set_ylabel("Probabilidad")
ax.set_title("Matriz de riesgos de E4: los de nivel 6 tienen mitigación en código", fontweight="bold")
fig.savefig(RAIZ / "docs/img/e4_riesgos.png", bbox_inches="tight")
