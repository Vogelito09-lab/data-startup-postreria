"""Genera notebooks/E4_validacion_lstm_markov.ipynb (parte analítica de E4 · Blindaje).

    python scripts/crear_notebook_e4.py
    jupyter nbconvert --to notebook --execute --inplace notebooks/E4_validacion_lstm_markov.ipynb

Backtesting walk-forward contra el ingenuo estacional, LSTM contra SARIMA con las mismas
métricas, cadena de Markov del ciclo de vida del cliente y validación de datos en la ingesta.
"""
from pathlib import Path

import nbformat as nbf

RAIZ = Path(__file__).resolve().parents[1]
md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell

celdas = [
    md("""# E4 · Validación honesta, LSTM y cadena de Markov

Proyecto integrador DATA STARTUP · DulceDato (postrería Salomé) · Analítica de Datos, unidad 3 (temas 3.3 y 3.4, validación de modelos)

Preguntas de esta entrega:

1. ¿El pronóstico de E3 le gana de verdad al modelo ingenuo estacional ("el próximo sábado vendo lo mismo que el sábado pasado") cuando se evalúa como se usaría, semana por semana?
2. ¿Una red recurrente (LSTM) mejora al SARIMA con las mismas métricas y los mismos días?
3. ¿Cómo se mueven los clientes entre nuevo, frecuente, en riesgo y perdido, y qué pasará en los próximos meses?
4. ¿La ingesta detiene registros imposibles antes de que lleguen al modelo?"""),
    code("""import json, sys, time, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
RAIZ = Path.cwd().parent
sys.path[:0] = [str(RAIZ / "services/tablero"), str(RAIZ / "services/modelos")]
import numpy as np, pandas as pd, matplotlib.pyplot as plt
from scipy import stats
import analitica as an, nucleo as nu

plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False, "axes.titleweight": "bold"})
CAFE, ROSA, CREMA, GRIS, AZUL = "#7a4a2e", "#d97a8c", "#e9c46a", "#8d8d8d", "#6a9fb5"
IMG = RAIZ / "docs/img"
df = an.preparar(pd.read_csv(RAIZ / "data/historial/pedidos_salome_clean.csv"))
cierres = an.cierres_registrados()
y = nu.serie_sarima(df)                                   # venta diaria desde 2022; cierres como faltantes
abierto = an.abiertos(y.index, cierres)
venta = an.serie_diaria(df).reindex(y.index, fill_value=0.0)
origenes = pd.date_range(nu.CORTE_PRUEBA, y.index[-1] - pd.Timedelta(days=6), freq="7D")
prueba = y.index[(y.index >= nu.CORTE_PRUEBA) & (y.index < origenes[-1] + pd.Timedelta(days=7)) & abierto & y.notna().to_numpy()]
print(f"{len(y):,} días de serie · {len(origenes)} semanas de prueba (origen cada sábado desde {origenes[0]:%d/%m/%Y}) · {len(prueba)} días abiertos evaluados")"""),
    md("""## 1. Por qué la validación tiene que respetar el tiempo

En una serie de tiempo el orden es información. Si se revuelven los días al azar (un K-Fold normal), el modelo entrena con diciembre de 2025 para "pronosticar" noviembre de 2025: ve el futuro y el error que reporta es más bajo que el que tendrá en la vida real. Por eso aquí se usa **walk-forward** (origen móvil):

1. Cada sábado del año de prueba (noviembre de 2025 a octubre de 2026) se toma solo la historia anterior a ese día.
2. Se vuelve a entrenar el modelo con esa historia.
3. Se pronostican los 7 días siguientes y se guardan.
4. Se avanza una semana y se repite. Son 52 ventanas.

Se prueban dos tipos de ventana de entrenamiento: **expansiva** (toda la historia desde 2022) y **móvil** de 3 años (olvida lo más viejo). La comparación es contra el **ingenuo estacional**: el pronóstico de cada día es la venta del mismo día de la semana anterior, que en cada origen ya se conoce."""),
    code("""def metr(real, pred):
    e = real - pred
    return {"MAE": float(e.abs().mean()), "RMSE": float(np.sqrt((e ** 2).mean())),
            "MASE": float(e.abs().mean() / (real - venta.shift(7)[real.index]).abs().mean()), "días": int(len(e))}

def walk_forward(ventana_dias=None, orden=(0, 0, 0), estacional=(0, 1, 1, 7)):
    pred = pd.Series(np.nan, index=y.index)
    for o in origenes:
        historia = y[y.index < o]
        if ventana_dias:
            historia = historia[historia.index >= o - pd.Timedelta(days=ventana_dias)]
        f = nu.pronostico(nu.ajustar_sarima(historia, orden, estacional), 7, cierres)
        pred.loc[f.index] = f.pronostico.to_numpy()
    return pred

inicio = time.perf_counter()
pred = {"Ingenuo estacional": venta.shift(7),
        "SARIMA, ventana expansiva": walk_forward(),
        "SARIMA, ventana móvil de 3 años": walk_forward(3 * 365)}
print(f"104 ajustes de SARIMA en {time.perf_counter() - inicio:.0f} s")
tabla = pd.DataFrame({k: metr(y[prueba], v[prueba]) for k, v in pred.items()}).T
tabla["mejora del MAE contra el ingenuo"] = 1 - tabla["MAE"] / tabla.loc["Ingenuo estacional", "MAE"]
tabla.round(3)"""),
    code("""semanas = []
for o in origenes:
    d = prueba[(prueba >= o) & (prueba < o + pd.Timedelta(days=7))]
    semanas.append({"origen": o, **{k: float((y[d] - v[d]).abs().mean()) for k, v in pred.items()}})
semanas = pd.DataFrame(semanas).set_index("origen")
gana = int((semanas["SARIMA, ventana expansiva"] < semanas["Ingenuo estacional"]).sum())
signo = stats.binomtest(gana, len(semanas), 0.5, alternative="greater")
print(f"El SARIMA tuvo menor error que el ingenuo en {gana} de {len(semanas)} semanas (prueba de signos: p = {signo.pvalue:.1e})")

fig, ax = plt.subplots(figsize=(12, 3.6))
ax.plot(semanas.index, semanas["Ingenuo estacional"], color=GRIS, marker="o", ms=3, label="ingenuo estacional")
ax.plot(semanas.index, semanas["SARIMA, ventana expansiva"], color=CAFE, marker="o", ms=3, label="SARIMA (walk-forward)")
ax.set_ylabel("error absoluto medio de la semana (MXN)")
ax.set_title("Backtesting walk-forward: error de cada una de las 52 semanas del año de prueba")
ax.legend(); plt.tight_layout(); plt.savefig(IMG / "e4_backtesting.png", dpi=150); plt.show()"""),
    md("""**Conclusión del backtesting.** El SARIMA reentrenado cada semana tiene un error absoluto medio de unos 500 pesos por día contra unos 650 del ingenuo estacional: **23% menos**, con MASE menor a 1 (MASE < 1 significa que le gana al ingenuo). Gana en la mayoría de las semanas y la prueba de signos descarta que sea suerte. La ventana móvil de 3 años da casi lo mismo que la expansiva, así que olvidar 2022 no ayuda ni estorba: el patrón semanal es estable.

Hay que decirlo completo: 500 pesos de error diario es mucho para un negocio que vende en promedio unos 550 pesos por día abierto. La venta de un día casi no depende de la del día anterior (en E3 el SARIMA terminó como un promedio por día de la semana), así que el pronóstico sirve para planear la semana, no para saber el monto exacto de cada día. Para el día a día la herramienta útil es el clasificador de días fuertes, que se apoya en los apartados."""),
    md("""## 2. Modelo recurrente: LSTM contra SARIMA

Una LSTM (Long Short-Term Memory) es una red recurrente: lee la serie día por día y guarda un estado interno, su "memoria". Las redes recurrentes simples sufren de **desvanecimiento del gradiente**: al entrenar, la señal del error se multiplica por pesos menores a 1 en cada paso hacia atrás y se apaga, así que no aprenden relaciones de más de unos cuantos días. La LSTM lo resuelve con una celda de memoria y tres compuertas (olvido, entrada y salida) que deciden qué guardar, qué borrar y qué entregar; el gradiente viaja por la celda casi sin multiplicarse.

Diseño, con la misma evaluación que el SARIMA para que la comparación sea justa:

- Entrada: los 28 días anteriores al origen (venta estandarizada, indicador de día cerrado y día de la semana) más el día de la semana de cada uno de los 7 días a pronosticar.
- Salida: los 7 días siguientes de una vez.
- Red: una capa LSTM de 32 unidades y una capa lineal. Pérdida: error cuadrático solo en días abiertos.
- Entrenamiento: con la historia anterior a cada origen; el último 15% sirve para detener el entrenamiento cuando deja de mejorar (early stopping). Se reentrena cada 4 semanas (13 veces en el año) y entre reentrenos solo se le dan los datos nuevos.
- Mismos días de prueba, mismas métricas (MAE, RMSE y MASE)."""),
    code("""import torch
torch.manual_seed(0); np.random.seed(0); torch.set_num_threads(4)
VENT, H = 28, 7
dow = np.eye(7)[y.index.dayofweek]
valores = y.fillna(0).to_numpy()
valido = abierto & ~np.isnan(y.to_numpy())

class LSTM(torch.nn.Module):
    def __init__(self, entradas, ocultas=32):
        super().__init__()
        self.lstm = torch.nn.LSTM(entradas, ocultas, batch_first=True)
        self.salida = torch.nn.Linear(ocultas + 7 * H, H)
    def forward(self, x, dias_futuros):
        _, (h, _) = self.lstm(x)
        return self.salida(torch.cat([h[-1], dias_futuros.flatten(1)], 1))

def entradas(media, desv):
    return np.column_stack([(valores - media) / desv, (~abierto).astype(float), dow])

def ventanas(X, z, hasta):
    t = range(VENT, hasta - H + 1)
    a = lambda xs: torch.tensor(np.array(xs), dtype=torch.float32)
    return (a([X[i - VENT:i] for i in t]), a([dow[i:i + H] for i in t]), a([z[i:i + H] for i in t]), a([valido[i:i + H] for i in t]))

def entrenar(hasta):
    media, desv = valores[:hasta].mean(), valores[:hasta].std()
    X = entradas(media, desv)
    xs, ds, ts, ms = ventanas(X, (valores - media) / desv, hasta)
    red = LSTM(X.shape[1]); opt = torch.optim.Adam(red.parameters(), lr=3e-3)
    corte = int(len(xs) * .85); mejor, estado, paciencia = np.inf, None, 0
    for epoca in range(200):
        red.train()
        for b in torch.randperm(corte).split(64):
            opt.zero_grad()
            perdida = (((red(xs[b], ds[b]) - ts[b]) ** 2) * ms[b]).sum() / ms[b].sum()
            perdida.backward(); opt.step()
        red.eval()
        with torch.no_grad():
            val = float(((red(xs[corte:], ds[corte:]) - ts[corte:]).abs() * ms[corte:]).sum() / ms[corte:].sum())
        if val < mejor - 1e-4:
            mejor, estado, paciencia = val, {k: v.clone() for k, v in red.state_dict().items()}, 0
        elif (paciencia := paciencia + 1) >= 15:
            break
    red.load_state_dict(estado)
    return red, X, media, desv, epoca + 1

inicio = time.perf_counter()
pred_lstm, epocas = pd.Series(np.nan, index=y.index), []
for k, o in enumerate(origenes):
    t0 = y.index.get_loc(o)
    if k % 4 == 0:
        red, X, media, desv, ep = entrenar(t0); epocas.append(ep)
    with torch.no_grad():
        p = red(torch.tensor(X[None, t0 - VENT:t0], dtype=torch.float32),
                torch.tensor(dow[None, t0:t0 + H], dtype=torch.float32)).numpy()[0] * desv + media
    p = np.clip(p, 0, None); p[~abierto[t0:t0 + H]] = 0
    pred_lstm.iloc[t0:t0 + H] = p
pred["LSTM (28 días, 32 unidades)"] = pred_lstm
print(f"13 entrenamientos en {time.perf_counter() - inicio:.0f} s · épocas hasta detenerse: {epocas}")
print(f"Parámetros de la red: {sum(p.numel() for p in red.parameters()):,}")
comparativa = pd.DataFrame({k: metr(y[prueba], pred[k][prueba]) for k in ["Ingenuo estacional", "SARIMA, ventana expansiva", "LSTM (28 días, 32 unidades)"]}).T
comparativa.round(3)"""),
    code("""fig, ax = plt.subplots(figsize=(12, 3.8))
ventana = y.index[(y.index >= "2026-04-25") & (y.index < "2026-06-06")]
ax.bar(ventana, y[ventana], color=CREMA, label="venta real")
ax.plot(ventana, pred["SARIMA, ventana expansiva"][ventana], color=CAFE, marker="o", ms=3, label="SARIMA")
ax.plot(ventana, pred["LSTM (28 días, 32 unidades)"][ventana], color=AZUL, marker="s", ms=3, label="LSTM")
ax.plot(ventana, pred["Ingenuo estacional"][ventana], color=GRIS, ls=":", label="ingenuo estacional")
ax.set_title("Seis semanas del año de prueba (incluye el 10 de mayo)"); ax.set_ylabel("MXN"); ax.legend(ncol=4, fontsize=8)
plt.tight_layout(); plt.savefig(IMG / "e4_lstm_vs_sarima.png", dpi=150); plt.show()
dif = (y[prueba] - pred["LSTM (28 días, 32 unidades)"][prueba]).abs() - (y[prueba] - pred["SARIMA, ventana expansiva"][prueba]).abs()
print(f"Diferencia media del error absoluto (LSTM menos SARIMA): {dif.mean():.1f} MXN por día, "
      f"prueba t pareada p = {stats.ttest_1samp(dif, 0).pvalue:.2f}")"""),
    md("""**Conclusión de la LSTM.** La red le gana con claridad al ingenuo estacional, pero no al SARIMA: su error es parecido y la diferencia entre los dos no es estadísticamente significativa. Tiene sentido. La LSTM brilla cuando hay relaciones largas y no lineales que recordar y muchos datos; aquí hay unos 1,400 días y la señal es casi solo el patrón semanal, que el SARIMA captura con un parámetro. La red necesita miles de parámetros, tarda más en entrenar, cambia un poco con la semilla y no da una banda de confianza. **Nos quedamos con el SARIMA en producción.** La LSTM quedaría como candidata si se agregan variables que el SARIMA no usa (apartados, clima, campañas)."""),
    md("""## 3. Cadena de Markov: ciclo de vida del cliente

Estados, revisados al cierre de cada mes para cada cliente a partir de su primera compra:

| Estado | Definición |
|---|---|
| nuevo | hizo su primera compra este mes |
| frecuente | compró este mes y ya había comprado antes |
| en riesgo | no compró este mes, pero sí en alguno de los dos meses anteriores |
| perdido | lleva tres meses o más sin comprar (puede volver: entonces pasa a frecuente) |

La **propiedad de Markov** dice que el estado del próximo mes depende solo del estado de este mes, no de cómo llegó ahí. La matriz de transición P tiene en cada renglón las probabilidades de pasar de un estado a cada uno de los otros y suma 1. Se estima contando las transiciones reales mes a mes de febrero de 2020 a octubre de 2025 (el año siguiente se reserva para comprobar las predicciones). La distribución a n meses es π₀ · Pⁿ."""),
    code("""p = df.groupby("pedido_id").agg(cliente=("cliente_id", "first"), fecha=("fecha_pedido", "first"))
p["mes"] = p["fecha"].dt.to_period("M")
meses = pd.period_range(p["mes"].min(), "2026-10", freq="M")
compro = (p.groupby(["cliente", "mes"]).size().unstack(fill_value=0).reindex(columns=meses, fill_value=0) > 0).to_numpy()
ESTADOS = ["nuevo", "frecuente", "en riesgo", "perdido"]

estado = np.full(compro.shape, None, dtype=object)
for i, fila in enumerate(compro):
    primero = int(fila.argmax()); ultimo = primero
    for j in range(primero, len(meses)):
        if fila[j]:
            estado[i, j] = "nuevo" if j == primero else "frecuente"; ultimo = j
        else:
            estado[i, j] = "en riesgo" if j - ultimo <= 2 else "perdido"
estado = pd.DataFrame(estado, columns=meses)

CORTE = pd.Period("2025-10", "M")
pares = [(estado.iloc[:, j], estado.iloc[:, j + 1]) for j in range(len(meses) - 1) if meses[j + 1] <= CORTE]
de = np.concatenate([a[a.notna() & b.notna()].to_numpy() for a, b in pares])
a_ = np.concatenate([b[a.notna() & b.notna()].to_numpy() for a, b in pares])
conteos = pd.crosstab(pd.Series(de, name="de"), pd.Series(a_, name="a")).reindex(index=ESTADOS, columns=ESTADOS, fill_value=0)
P = conteos.div(conteos.sum(axis=1), axis=0)
print(f"{len(de):,} transiciones observadas de {compro.shape[0]} clientes")
display(conteos)
P.round(3)"""),
    code("""import seaborn as sns
fig, ax = plt.subplots(figsize=(5.6, 4.2))
sns.heatmap(P, annot=True, fmt=".2f", cmap="YlOrBr", vmin=0, vmax=1, cbar=False, ax=ax)
ax.set_xlabel("estado el mes siguiente"); ax.set_ylabel("estado este mes"); ax.set_title("Matriz de transición mensual")
plt.tight_layout(); plt.savefig(IMG / "e4_markov.png", dpi=150); plt.show()"""),
    md("""Lectura de la matriz:

- Un cliente nuevo casi nunca repite al mes siguiente (13%); 87% pasa a en riesgo. La primera compra es, en general, para una ocasión (un cumpleaños, una fecha especial).
- Un cliente frecuente repite el mes siguiente 22% de las veces. Salomé no vende algo de consumo semanal: se compra pastel cuando hay celebración.
- En riesgo es el estado decisivo: 13% vuelve a comprar, 47% sigue en riesgo y 41% se pierde.
- Perdido es casi absorbente (98% se queda), pero no del todo: 2% regresa cada mes. Con cientos de clientes perdidos, ese 2% son varios pedidos al mes.

**Predicción a n pasos.** Se toma la distribución de los clientes que ya existían en octubre de 2025 y se proyecta con Pⁿ. El año de prueba permite comparar contra lo que pasó."""),
    code("""pi0 = estado[CORTE].value_counts().reindex(ESTADOS, fill_value=0)
existentes = estado[CORTE].notna()
filas = []
for n in [1, 2, 3, 6, 9, 12]:
    pn = (pi0 / pi0.sum()).to_numpy() @ np.linalg.matrix_power(P.to_numpy(), n)
    obs = estado.loc[existentes, CORTE + n].value_counts(normalize=True).reindex(ESTADOS, fill_value=0)
    filas.append({"meses adelante": n, "mes": str(CORTE + n),
                  **{f"{e} (pred.)": round(100 * v, 1) for e, v in zip(ESTADOS[1:], pn[1:])},
                  **{f"{e} (real)": round(100 * v, 1) for e, v in zip(ESTADOS[1:], obs.to_numpy()[1:])}})
n_pasos = pd.DataFrame(filas).set_index("meses adelante")
print("Clientes en octubre de 2025:", pi0.to_dict())
n_pasos"""),
    code("""valores_p, vectores = np.linalg.eig(P.to_numpy().T)
estacionaria = np.real(vectores[:, np.argmin(np.abs(valores_p - 1))]); estacionaria /= estacionaria.sum()
print("Distribución de largo plazo (estacionaria):", {e: round(float(v), 1) for e, v in zip(ESTADOS, 100 * estacionaria)})
activos = pi0[["nuevo", "frecuente"]].sum()
print(f"Clientes en riesgo en octubre de 2025: {pi0['en riesgo']} · de ellos se esperan recuperar al mes: {pi0['en riesgo'] * P.loc['en riesgo', 'frecuente']:.1f}")"""),
    md("""**Interpretación.** A un mes la predicción casi coincide con lo real (diferencias de décimas de punto). A 6 y 12 meses la cadena sobreestima un poco a los frecuentes y en riesgo: en el año de prueba los clientes viejos regresaron menos que en el promedio histórico. Hay dos razones. Primero, la propiedad de Markov no se cumple del todo: "en riesgo" junta a quien dejó de comprar hace uno o dos meses, y quien lleva dos meses regresa menos. Segundo, la matriz promedia seis años y el comportamiento cambia (deriva).

Decisión para Salomé: el momento de actuar es cuando un cliente entra a "en riesgo". Un mensaje con su postre de la última vez, uno o dos meses después de la compra, ataca justo la transición de 41% hacia perdido. Si con eso la probabilidad de volver sube de 13% a 20%, con unas 26 personas en riesgo cada mes son cerca de 2 pedidos más al mes."""),
    md("""## 4. Deriva de datos y del modelo: cuándo reentrenar

La deriva es cuando los datos nuevos dejan de parecerse a los de entrenamiento (deriva de datos) o cuando el error del modelo crece aunque los datos se vean iguales (deriva del modelo). Se vigila el error del SARIMA por trimestre del año de prueba y el promedio de venta contra el del entrenamiento."""),
    code("""e = (y[prueba] - pred["SARIMA, ventana expansiva"][prueba]).abs()
ingenuo_e = (y[prueba] - pred["Ingenuo estacional"][prueba]).abs()
trimestres = pd.DataFrame({"venta media": y[prueba].groupby(prueba.to_period("Q")).mean(),
                           "MAE SARIMA": e.groupby(prueba.to_period("Q")).mean(),
                           "MAE ingenuo": ingenuo_e.groupby(prueba.to_period("Q")).mean()})
entreno = y[(y.index < nu.CORTE_PRUEBA) & abierto]
print(f"Venta media por día abierto en entrenamiento: {entreno.mean():.0f} MXN · en el año de prueba: {y[prueba].mean():.0f} MXN")
print(f"Prueba de Kolmogorov-Smirnov, últimos 12 meses de entrenamiento contra año de prueba: p = {stats.ks_2samp(entreno[-300:], y[prueba]).pvalue:.2f}")
trimestres.round(0)"""),
    md("""El error del SARIMA se mantiene entre unos 460 y 530 pesos en todos los trimestres y siempre por debajo del ingenuo (el último trimestre solo tiene octubre). La venta media sí subió contra el promedio de todo el entrenamiento, porque el negocio creció, pero su distribución no es distinta de la del último año de entrenamiento (Kolmogorov-Smirnov). No hay señal de deriva que obligue a cambiar el modelo. Regla que dejamos en el sistema: el SARIMA se reentrena cada mes con los pedidos nuevos (tarda segundos), y se revisa a mano si el MAE de un mes supera en 30% al del backtesting o si el ingenuo le gana tres semanas seguidas."""),
    md("""## 5. Validación de datos en la ingesta: la primera defensa contra el envenenamiento

Si alguien con la llave de la API (o un error de captura grave) sube pedidos imposibles, el modelo aprendería de basura: por ejemplo, 5,000 pasteles un sábado inflarían el pronóstico de todos los sábados. Por eso la API de ingesta (`services/ingesta/app.py`, función `regla_negocio`) rechaza la carga completa con un error 422 cuando algún renglón es imposible, antes de guardarlo en el data lake. Las reglas distinguen lo imposible de lo que el worker sabe corregir:

| Se rechaza en la ingesta | Pasa y lo corrige el worker |
|---|---|
| `cliente_id` que no es un código (por ejemplo, un nombre) | unidades en texto ("dos", "2 pz") |
| fechas que no existen o fuera de 2020 al año próximo | fechas en DD/MM/AAAA o al revés |
| más de un año entre pedido y entrega | unidades negativas o con un cero de más (10 en vez de 1) |
| más de 100 unidades, precio mayor a 20,000 o total mayor a 100,000 | precio o unidades vacíos |
| precios o totales negativos o que no son números | totales mal sumados |"""),
    code("""import importlib.util
spec = importlib.util.spec_from_file_location("api_ingesta", RAIZ / "services/ingesta/app.py")
ingesta = importlib.util.module_from_spec(spec); sys.modules["api_ingesta"] = ingesta; spec.loader.exec_module(ingesta)

crudo = (RAIZ / "data/historial/pedidos_salome_2020_2026.csv").read_bytes()
print("Historial crudo completo, con sus errores de captura:", ingesta._validar_csv(crudo), "renglones aceptados")

base = dict(zip(ingesta.COLUMNAS, "8001,C0042,2026-11-03,20:41,2026-11-05,Cheesecake frutos rojos entero,Pasteles enteros,1,590,590,WhatsApp,Domicilio,Transferencia".split(",")))
ataques = {"5,000 pasteles un sábado": {"unidades": "5000"}, "nombre real en lugar del código": {"cliente_id": "Ana López"},
           "fecha imposible": {"fecha_entrega": "2026-02-30"}, "entrega en 2031": {"fecha_entrega": "2031-05-10"},
           "precio negativo": {"precio_unitario": "-590"}, "total gigante": {"total": "9999999"}}
pd.DataFrame([{"caso": k, "resultado": ingesta.regla_negocio({**base, **v}) or "pasa"} for k, v in ataques.items()]
             + [{"caso": "error que se corrige: 'dos' unidades", "resultado": ingesta.regla_negocio({**base, "unidades": "dos"}) or "pasa"}]).set_index("caso")"""),
    md("""Las mismas reglas tienen pruebas automáticas en `tests/test_ingesta.py` (8 casos imposibles que se rechazan, 7 errores corregibles que pasan, el historial completo que entra y el mismo filtro para la ruta JSON). Es la misma defensa vista desde la seguridad (integridad, la "I" de la tríada CIA) y desde la analítica (un modelo solo es tan bueno como sus datos)."""),
    md("""## 6. Conclusiones

1. **Backtesting honesto:** con walk-forward de 52 semanas el SARIMA le gana al ingenuo estacional, con 23% menos error absoluto medio y MASE menor a 1. El resultado de E3 se sostiene cuando el modelo se reentrena como se usaría.
2. **LSTM contra SARIMA:** la red le gana al ingenuo pero no al SARIMA, con las mismas métricas y los mismos días. Con esta serie corta y dominada por el patrón semanal, el modelo simple es mejor elección: más rápido, estable y con banda de confianza.
3. **Cadena de Markov:** la matriz estimada con los pedidos predice bien la distribución de clientes a un mes y se desvía un poco a 6 y 12 meses. El punto de acción es el estado "en riesgo".
4. **Deriva:** el error es estable en los cuatro trimestres; se reentrena cada mes y se revisa con dos alarmas concretas.
5. **Validación en la ingesta:** los registros imposibles no llegan al data lake ni al modelo, y el historial completo, con sus errores corregibles, sí entra."""),
    code("""resultados = {"backtesting": tabla.round(4).reset_index(names="modelo").to_dict("records"),
              "semanas_ganadas_sarima": gana, "semanas": len(semanas), "p_signos": float(signo.pvalue),
              "lstm_vs_sarima": comparativa.round(4).reset_index(names="modelo").to_dict("records"),
              "markov_matriz": P.round(4).to_dict(), "markov_n_pasos": n_pasos.reset_index().to_dict("records"),
              "markov_estacionaria": dict(zip(ESTADOS, np.round(estacionaria, 4).tolist()))}
(RAIZ / "docs/resultados_e4.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("docs/resultados_e4.json guardado")"""),
]

nb = nbf.v4.new_notebook(cells=celdas, metadata={"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}})
nbf.write(nb, RAIZ / "notebooks/E4_validacion_lstm_markov.ipynb")
print("notebooks/E4_validacion_lstm_markov.ipynb")
