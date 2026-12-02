# Screener de CEDEARs

Filtra y ordena las empresas que tienen CEDEARs en Argentina según indicadores de análisis
fundamental. Los filtros se pueden configurar con valores fijos o **comparando cada empresa
contra su sector**. Los datos se descargan de Yahoo Finance (gratis, sin registrarse).

> Herramienta de análisis. No constituye una recomendación de inversión.

## Instalación

Requiere Python 3.10 o superior.

```bash
python -m venv .venv
source .venv/bin/activate        # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Uso

### Aplicación web (recomendado)

```bash
streamlit run app.py
```

Se abre en el navegador. La primera vez tarda unos minutos en descargar los datos de las ~170
empresas. Después queda guardado en la carpeta `cache/` por 24 horas.

- **Filtros:** editá la tabla directamente (activar, modo, operador, valor, factor, percentil, peso).
- **Configuración base:** elegí `default.yaml` (tus filtros originales) o `sector_relative.yaml`
  (comparación contra el sector). Con *Guardar configuración* descargás tus cambios en YAML y
  después los podés volver a cargar.
- **Ranking:** puntaje de 0 a 100, filtros que no cumple cada empresa y descarga a Excel.
- **Detalle por empresa:** cada indicador contra la mediana de su sector y el umbral aplicado.
- **Sectores:** valores de referencia de cada sector.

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
- **Lista de CEDEARs:** `data/cedears.csv` está armada a mano con los símbolos de Yahoo. Verificala
  contra la lista oficial de BYMA y agregá o quitá tickers según haga falta.
- **Datos locales:** no se incluyen todavía la liquidez en BYMA, el precio en pesos ni el premio
  contra el CCL.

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
cedear_screener/export.py    exportación a Excel
configs/                     configuraciones de filtros
data/cedears.csv             universo de CEDEARs
tests/                       tests con datos sintéticos
```
