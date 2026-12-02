# Warrencito

**Screener fundamental de CEDEARs.**

Filtra y ordena las empresas que tienen CEDEARs en Argentina según indicadores de análisis
fundamental. Los filtros se pueden configurar con valores fijos o **comparando cada empresa
contra su sector**. Además muestra los datos del CEDEAR en BYMA: precio en pesos, ratio,
volumen operado y si está caro o barato contra el dólar CCL.

Fuentes (todas gratuitas, sin registrarse):

| Dato | Fuente |
|---|---|
| Balances, precios en EE.UU. y sector | Yahoo Finance (vía `yfinance`) |
| Precios y volumen de los CEDEARs en BYMA, CCL implícito | [data912.com](https://data912.com) (API gratuita mantenida por un particular) |
| Lista oficial de CEDEARs y ratios de conversión | Banco Comafi |
| Dólar CCL de referencia (alternativo) | dolarapi.com |

> Herramienta de análisis. No constituye una recomendación de inversión.

## Instalación

Requiere Python 3.10 o superior.

```bash
python -m venv .venv
source .venv/bin/activate        # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Uso

### En Windows: con doble clic

Hacé doble clic en **`iniciar.bat`**. La primera vez crea el entorno e instala las
dependencias (tarda unos minutos); las siguientes abre la app directamente y solo reinstala
dependencias si cambiaron. Para cerrar la app, cerrá la ventana negra.

Para tenerlo en el escritorio: clic derecho sobre `iniciar.bat` → **Mostrar más opciones** →
**Enviar a** → **Escritorio (crear acceso directo)**.

### Aplicación web (recomendado)

```bash
streamlit run app.py
```

Se abre en el navegador. La primera vez tarda unos minutos en descargar los datos de las ~170
empresas. Después queda guardado en la carpeta `cache/` por 24 horas (los precios de BYMA,
15 minutos).

- **Filtros:** editá la tabla directamente (activar, modo, operador, valor, factor, percentil, peso).
- **Configuración base:** elegí `default.yaml` (tus filtros originales) o `sector_relative.yaml`
  (comparación contra el sector). Con *Guardar configuración* descargás tus cambios en YAML y
  después los podés volver a cargar.
- **Ranking:** puntaje de 0 a 100, filtros que no cumple cada empresa, precio del CEDEAR en pesos,
  volumen en BYMA, premio contra el CCL y descarga a Excel.
- **Detalle por empresa:** datos del CEDEAR (precio, ratio, CCL implícito, premio), gráficos de
  ventas, ganancia, márgenes y EPS de los últimos años, posición de la empresa dentro de su sector
  y cada indicador contra la mediana del sector.
- **Mapa:** gráfico de dispersión de todo el universo con dos indicadores a elección
  (por ejemplo P/E contra ROIC) para ver de un vistazo las empresas baratas y rentables.
- **Sectores:** valores de referencia de cada sector.
- **Actualizar lista de CEDEARs:** regenera `data/cedears.csv` con la lista oficial.

### Línea de comandos

```bash
python cli.py
```

```bash
python cli.py --config configs/sector_relative.yaml --top 30 --solo-cumplen
```

```bash
python cli.py --tickers AAPL MSFT KO MELI --refresh
```

```bash
python cli.py --actualizar-lista
```

Genera `resultados.xlsx` con las hojas Ranking, Todos los indicadores, Detalle filtros,
Referencia sectores y Configuración.

## Configuración

Los archivos de `configs/` definen cada filtro:

```yaml
pe: {enabled: true, mode: absolute, operator: "<", value: 25, sector_factor: 1.0, percentile: 50, weight: 1}
```

| Campo | Significado |
|---|---|
| `enabled` | Si el filtro se aplica |
| `mode` | `absolute` (valor fijo), `sector_relative` (contra la mediana del sector) o `sector_percentile` (estar en el X% mejor del sector) |
| `operator` | `<`, `<=`, `>`, `>=` |
| `value` | Umbral del modo `absolute`. Los porcentajes van en % (35 = 35%) |
| `sector_factor` | Modo `sector_relative`: 1.2 = 20% mejor que el sector, 0.8 = 20% por debajo |
| `percentile` | Modo `sector_percentile`: 30 = estar en el 30% mejor del sector |
| `weight` | Peso en el puntaje |

En `settings` se elige mediana o promedio del sector, qué hacer si falta un dato, capitalización
mínima, sectores o países a excluir y los filtros que **no aplican** a ciertos sectores (por
ejemplo, a los bancos no se les exige margen bruto ni current ratio).

### Puntaje

Cada filtro cumplido suma su peso. El puntaje es el porcentaje del peso total aplicable a esa
empresa. Así se ven también las empresas que fallan uno o dos filtros, no solo las que cumplen todo.

## Datos del mercado argentino

- **Ratio:** cantidad de CEDEARs equivalentes a una acción (20:1 = 20 CEDEARs por acción).
- **CCL implícito:** precio del CEDEAR en pesos × ratio ÷ precio de la acción en dólares.
- **CCL de referencia:** mediana del CCL implícito de los 30 CEDEARs más operados.
- **Premio vs CCL:** cuánto se aleja el CCL implícito del CEDEAR del de referencia. +2% significa
  que el CEDEAR está 2% más caro que comprar la acción en EE.UU. al dólar CCL; −2%, más barato.
- **Volumen BYMA:** monto operado en pesos en la última rueda.

Ambos se pueden usar como filtros (`volumen_ars_mm` y `premio_ccl`, desactivados por defecto) y
`settings.min_volume_ars_mm` excluye directamente los CEDEARs con poco volumen.

### Lista de CEDEARs

`data/cedears.csv` se arma combinando la lista oficial de Comafi (ratio oficial) con los CEDEARs
que publica data912 (incluye otros emisores). La columna `fuente` indica de dónde viene cada ratio:
`comafi`, `data912`, `estimado` (deducido con el CCL de referencia: verificalo; a estos no se les
calcula el premio) o `manual`. Para agregar un CEDEAR a mano, agregá una fila con `fuente`
igual a `manual`: se conserva al actualizar la lista.

## Indicadores

**Filtros originales:** P/E < 25 · Crecimiento EPS 5a > 0% · Crecimiento ventas 5a > 5% ·
Current ratio > 1 · Margen operativo > 0% · Margen neto > 20% · Margen bruto > 35% ·
EBITDA > 0 · Deuda LP/PN < 0.5 · ROIC > 5% (el "retorno sobre la inversión").

**Indicadores adicionales** (desactivados en `default.yaml`): ROE, PEG, EV/EBITDA,
FCF yield, cobertura de intereses, deuda neta/EBITDA, Piotroski F-Score, Altman Z-Score,
dilución de acciones, años con EPS positivo y precio contra la media de 200 días.

La pestaña *Indicadores* de la app describe cada uno.

## Limitaciones a tener en cuenta

- **Historia de 4 años:** Yahoo Finance suele dar 4 años de balances anuales, así que los
  crecimientos "5 años" se calculan con el historial disponible (la app lo indica). Para tener
  5 años o más hace falta una fuente paga, como Financial Modeling Prep.
- **Crecimiento con EPS negativo:** si el EPS del año inicial o final es negativo, el crecimiento
  queda sin dato.
- **Referencia del sector:** el promedio del sector se calcula sobre las empresas con CEDEAR, no
  sobre todo el mercado de EE.UU. Los sectores con pocas empresas se comparan contra todo el universo.
- **data912 es un servicio gratuito de un particular:** puede dejar de funcionar. Si no responde,
  la app sigue funcionando solo con los datos fundamentales y lo avisa.
- **Volumen de un solo día:** la liquidez es la de la última rueda, no un promedio.
- **CEDEARs de bolsas no estadounidenses** (Alemania, Londres) quedan fuera de la lista automática.

## Tests

```bash
python -m pytest
```

## Estructura

```
app.py                       interfaz web (Streamlit)
cli.py                       línea de comandos
cedear_screener/metrics.py   cálculo de indicadores
cedear_screener/screener.py  filtros, comparación con el sector y puntaje
cedear_screener/data.py      descarga de Yahoo Finance y caché
cedear_screener/local_market.py  precios de BYMA, ratios, CCL y lista de CEDEARs
cedear_screener/charts.py    gráficos
cedear_screener/export.py    exportación a Excel
configs/                     configuraciones de filtros
data/cedears.csv             universo de CEDEARs
tests/                       tests con datos sintéticos
```
