# StudyVlog

Registro y estadísticas de estudio, 100 % local. Interfaz Fluent (estilo Windows 11) creada con PySide6 y PyQt-Fluent-Widgets.

## Contenido

- [Capturas](#capturas)
- [Características](#características)
- [Requisitos](#requisitos)
- [Instalación](#instalación)
- [Uso](#uso)
- [Actividad y análisis](#actividad-y-análisis)
- [Estadísticas realistas](#estadísticas-realistas)
- [Datos y privacidad](#datos-y-privacidad)
- [Estructura del proyecto](#estructura-del-proyecto)
- [Pruebas](#pruebas)
- [Créditos](#créditos)
- [Licencia](#licencia)

## Capturas

Imágenes con datos de ejemplo. Haz clic en una para verla en grande.

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/capturas/estudiar.png"><img src="docs/capturas/estudiar.png" alt="Nueva sesión"></a>
      <br><sub><b>Nueva sesión</b></sub>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/capturas/sesion.png"><img src="docs/capturas/sesion.png" alt="Sesión en curso"></a>
      <br><sub><b>Sesión en curso</b></sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/capturas/resultado.png"><img src="docs/capturas/resultado.png" alt="Recomendación y valoración"></a>
      <br><sub><b>Recomendación y valoración</b></sub>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/capturas/estadisticas-dia.png"><img src="docs/capturas/estadisticas-dia.png" alt="Resumen del día"></a>
      <br><sub><b>Resumen del día</b></sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/capturas/apps-y-sitios.png"><img src="docs/capturas/apps-y-sitios.png" alt="Tiempo por app y sitio"></a>
      <br><sub><b>Tiempo por app y sitio</b></sub>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/capturas/categorias.png"><img src="docs/capturas/categorias.png" alt="Categorías de apps"></a>
      <br><sub><b>Categorías de apps</b></sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/capturas/patrones.png"><img src="docs/capturas/patrones.png" alt="Patrones detectados"></a>
      <br><sub><b>Patrones detectados</b></sub>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/capturas/calendario.png"><img src="docs/capturas/calendario.png" alt="Calendario de calor"></a>
      <br><sub><b>Calendario de calor</b></sub>
    </td>
  </tr>
</table>

## Características

### Sesiones de estudio

- Sesiones organizadas por materia.
- Tres modos: **Pomodoro** (trabajo, descanso y repeticiones), **Temporizador** y **Cronómetro**.
- Pausar, saltar fase, terminar o descartar.
- Sesiones manuales para anotar estudio no registrado (aparte, como no verificadas).
- Si la aplicación se cierra a mitad de una sesión, al abrirla ofrece recuperarla.
- Objetivo de la sesión y lista de tareas por materia.
- Al terminar: valoración opcional (concentración, cansancio y objetivo) y una recomendación basada en la sesión y en tu historial.
- Modo experimento en Pomodoro: alterna al azar dos duraciones de descanso para compararlas.

### Estadísticas

- Vistas por día, semana, mes o total, filtrables por materia.
- Tiempo real estudiado, hora de inicio y fin, intervalo total, concentración y bloque continuo más largo.
- Índice de enfoque (0 a 100) con su desglose: apps, pausas, continuidad, plan y tu valoración.
- Tiempo por aplicación, sitio y categoría, y tiempo con Spotify sonando.
- Patrones detectados con todo tu historial (ver [Actividad y análisis](#actividad-y-análisis)).
- Comparaciones con días y periodos anteriores, franja en la que más estudias y rachas.
- Gráficas de barras apiladas, línea de tiempo y calendario de calor.
- Frases automáticas de resumen.
- Se actualizan al abrir la aplicación, al cambiar de vista y mientras estudias. Los totales y el tiempo por aplicación incluyen la sesión en curso; el índice de enfoque y los patrones se calculan con sesiones terminadas.

### Apps

Lista de las aplicaciones y sitios usados al estudiar, para clasificar cada uno como estudio, neutral, distracción, juego o «no contar».

### Hábitos

Función opcional que se activa en Ajustes. Si un día no marcas un hábito, las estadísticas de ese día lo indican.

### Ajustes

- Tema claro, oscuro (negro puro, pensado para pantallas OLED) o del sistema, y color de acento.
- Zoom de la interfaz (se aplica al reiniciar).
- Metas, valores por defecto, sonido, formato de hora y secciones visibles.
- Activar o desactivar el registro de aplicaciones.
- Exportación a CSV, respaldo e importación.

La interfaz es adaptable: en ventanas pequeñas la barra lateral se contrae y las tarjetas se reacomodan.

### Fluidez

Las transiciones de página, las gráficas, el anillo de la sesión y el desplazamiento con la rueda se dibujan al ritmo del monitor (60, 75, 120, 144 Hz…). Las animaciones internas de la librería de interfaz (menú lateral, interruptores y diálogos) conservan su propio ritmo.

## Requisitos

- Windows 10 u 11 (la detección de inactividad y de aplicaciones solo funciona en Windows).
- Python 3 (probado con Python 3.13) con `PySide6` y `PySide6-Fluent-Widgets`. SQLite viene incluido en Python.

## Instalación

```bash
git clone https://github.com/ImJustSebas/VlogStudy-App.git
cd VlogStudy-App
pip install -r requirements.txt
```

## Uso

Haz doble clic en `StudyVlog.pyw` o ejecuta:

```bash
python main.py
```

La aplicación comienza vacía. Crea tus materias en la sección **Materias** e inicia tu primera sesión en **Estudiar**.

## Actividad y análisis

- Durante el tiempo de trabajo (no en pausas ni descansos) se registra la aplicación en primer plano (también apps instaladas desde Chrome, el Explorador y juegos), el nombre del sitio web y la canción que suena en la aplicación de Spotify. No se registran las ventanas del sistema ni la propia StudyVlog. Se desactiva en Ajustes.
- No se guardan direcciones web, pulsaciones ni el título completo de las páginas.
- En la sección **Apps** eliges qué es estudio, neutral, distracción o juego, en general o por materia.
- Las sesiones cortas y descartadas se guardan sin mostrarse y solo alimentan los análisis.
- Se registran las fases de cada sesión (planeado y real), las pausas con su motivo y los saltos.
- El análisis corre en segundo plano al abrir la aplicación, al terminar, valorar o borrar una sesión, al cambiar categorías y al importar o borrar datos. Cuando faltan sesiones, la mayoría de los patrones indica cuántas.

| Patrón | Qué compara |
|---|---|
| Tendencia | Si estudias más o menos que antes, según la pendiente típica de las últimas semanas |
| Ritmo y meta | Días por semana, duración de un día típico y una meta diaria realista |
| Mejores horas y mejor día | Índice de enfoque por franja de dos horas y por día de la semana |
| Cuándo estudias de corrido | Pausas por hora y minuto de la primera pausa |
| Descansos | Tiempo sin pausar tras cada duración, demora en volver, abandonos y distracciones |
| Duración de bloque y música | Enfoque entre dos duraciones de trabajo, y con o sin Spotify |
| Punto de fatiga | Cuándo suele llegar la primera pausa |
| Antes de pausar | Distracciones que preceden a las pausas |
| Objetivos, tareas y abandonos | Cumplimiento de objetivos, tareas completadas y sesiones sin terminar |
| Hábitos | Tiempo estudiado los días que cumples cada hábito y los que no |

Las comparaciones exigen un mínimo de sesiones por grupo y distinguen entre diferencia consistente, tendencia y sin diferencia.

### Se adapta a tus datos

Todo son cálculos estadísticos en tu equipo, sin inteligencia artificial ni conexión.

- **Con pocos datos** muestra primeras señales y cuánto falta para cada patrón, y evita comparaciones que serían casualidad.
- **Al ordenar horarios y días**, los grupos pequeños se acercan a tu media general para que una sesión afortunada no gane.
- **Con muchos datos** los patrones se calculan con los últimos 4 meses (si hay al menos 60 sesiones en ellos), y «gran sesión» se mide contra tus propias sesiones.
- Las muestras pequeñas se comparan por remuestreo y las grandes con la aproximación normal, mucho más rápida.

Limitaciones: el sitio se deduce del título de la ventana. En sitios poco conocidos puede salir «Otra página», un nombre aproximado o un fragmento corto del título. El nombre de las apps instaladas desde Chrome y de algunas apps de Windows también sale del título de la ventana. En las ventanas InPrivate de Edge no se registra el sitio, pero las de incógnito de Chrome no se pueden distinguir. La música solo se detecta en la aplicación de escritorio de Spotify.

## Estadísticas realistas

- Toda pausa queda registrada: descansos alargados, pausas durante el estudio y esperas entre fases.
- Sin actividad de teclado ni ratón durante el límite configurado en Ajustes (10 minutos por defecto), la sesión se pausa y ese tiempo se descuenta. Hay un aviso un minuto antes; si estudias en papel, mueve el ratón. No se pausa si un programa mantiene la pantalla encendida (como un video) y la app en primer plano no es de distracción, juego ni «no contar» (máximo 90 minutos).
- La concentración se calcula dentro de cada sesión: el tiempo entre sesiones no la reduce.
- Si el equipo se suspende o la aplicación se congela más de 60 segundos, ese tiempo no cuenta.
- Las sesiones manuales aparecen como «no verificadas» y no suman a totales, metas ni rachas.
- Un mismo instante no cuenta dos veces, solo se permite una ventana abierta y los cambios de reloj se señalan.

### Limitaciones

No detecta distracciones fuera del equipo, simuladores de ratón ni ediciones manuales de la base de datos.

## Datos y privacidad

Todo se guarda en `%LOCALAPPDATA%\StudyVlog`: `studyvlog.db` (SQLite), `settings.json` y `backups/` (un respaldo por día, se conservan 7). Nada se envía fuera del equipo.

La primera vez, los datos de versiones anteriores (`data/data.json` o `%APPDATA%\StudyVlog`) se copian y migran; el original no se modifica. La variable `STUDYVLOG_DATA` permite usar otra carpeta.

Si la base de datos se daña, se restaura el respaldo más reciente y se avisa. Los registros ilegibles se apartan sin borrarlos.

El respaldo manual (JSON) incluye toda la actividad registrada, así que compártelo con cuidado. La exportación a CSV solo incluye las sesiones visibles.

Antes de importar o de usar «Borrar todo» se guarda una copia JSON en la carpeta de datos. Esa copia y los respaldos diarios no se eliminan con «Borrar todo»: bórralos a mano si no quieres conservarlos.

## Estructura del proyecto

```text
VlogStudy-App/
├── main.py              Punto de entrada
├── StudyVlog.pyw        Punto de entrada sin consola
├── requirements.txt     Dependencias
├── LICENSE              Licencia GPLv3
├── studyvlog/           Código de la aplicación
│   ├── app.py           Ventana principal
│   ├── timeengine.py    Motor de tiempo de las sesiones
│   ├── stats.py         Cálculo de estadísticas
│   ├── storage.py       Persistencia (SQLite)
│   ├── tracker.py       Aplicaciones en uso y Spotify
│   ├── categories.py    Categorías de apps y sitios
│   ├── analysis.py      Análisis en segundo plano
│   ├── charts.py        Gráficas
│   ├── motion.py        Animaciones al ritmo del monitor
│   ├── widgets.py       Componentes de interfaz
│   ├── theme.py         Colores y tema
│   ├── appearance.py    Negro puro y estilo de la interfaz
│   ├── activity.py      Detección de inactividad
│   ├── util.py          Formato de fechas y duraciones
│   ├── views/           Pantallas
│   └── assets/          Icono
├── tests/               Pruebas unitarias
└── docs/capturas/       Imágenes de este documento
```

## Pruebas

```bash
python -m unittest discover -s tests
```

## Créditos

Icono «Books» de [Microsoft Fluent Emoji](https://github.com/microsoft/fluentui-emoji), licencia MIT (ver `studyvlog/assets/ICON-LICENSE.txt`).

## Licencia

Copyright © 2026 ImJustSebas.

StudyVlog es software libre bajo la [GNU General Public License v3.0](LICENSE) o posterior. Puedes descargarlo, usarlo, estudiarlo, modificarlo y compartirlo. Si lo redistribuyes, con o sin cambios, debes conservar el aviso de autoría, indicar tus modificaciones y publicarlo con su código fuente bajo la misma licencia. Se ofrece sin ninguna garantía.
