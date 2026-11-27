# StudyVlog

Registro y estadísticas de estudio, 100 % local. Interfaz Fluent (estilo Windows 11) creada con PySide6 y PyQt-Fluent-Widgets.

## Contenido

- [Características](#características)
- [Requisitos](#requisitos)
- [Instalación](#instalación)
- [Uso](#uso)
- [Estadísticas realistas](#estadísticas-realistas)
- [Datos y privacidad](#datos-y-privacidad)
- [Estructura del proyecto](#estructura-del-proyecto)
- [Pruebas](#pruebas)

## Características

### Sesiones de estudio

- Sesiones organizadas por materia.
- Tres modos: **Pomodoro** (trabajo, descanso y repeticiones), **Temporizador** y **Cronómetro**.
- Pausar, saltar fase, terminar o descartar.
- Si la aplicación se cierra a mitad de una sesión, al abrirla ofrece recuperarla.

### Estadísticas

- Vistas por día, semana, mes o total, filtrables por materia.
- Tiempo real estudiado, hora de inicio y fin, intervalo total, concentración y bloque continuo más largo.
- Comparaciones con días y periodos anteriores, mejor franja horaria y rachas.
- Gráficas de barras apiladas, línea de tiempo y calendario de calor.
- Frases automáticas de resumen.
- Se actualizan al abrir la aplicación, al cambiar de vista y mientras estudias (incluyen la sesión en curso).

### Hábitos

Función opcional que se activa en Ajustes. Si un día no marcas un hábito, las estadísticas de ese día lo indican.

### Ajustes

- Tema claro, oscuro o del sistema y color de acento.
- Zoom de la interfaz (se aplica al reiniciar).
- Metas, valores por defecto, sonido, formato de hora y secciones visibles.
- Exportación a CSV, respaldo e importación.

La interfaz es adaptable: en ventanas pequeñas la barra lateral se contrae y las tarjetas se reacomodan.

## Requisitos

- Windows 10 u 11 (la detección de inactividad solo funciona en Windows).
- Python 3 (probado con Python 3.13).
- Dependencias: `PySide6` y `PySide6-Fluent-Widgets`.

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

## Estadísticas realistas

- Toda pausa queda registrada: descansos alargados, pausas durante el estudio y esperas entre fases.
- Sin actividad de teclado ni ratón durante el límite configurado en Ajustes (10 minutos por defecto), la sesión se pausa y ese tiempo se descuenta. Hay un aviso un minuto antes; si estudias en papel, mueve el ratón.
- Si el equipo se suspende o la aplicación se congela más de 60 segundos, ese tiempo no cuenta.
- Las sesiones manuales aparecen como «no verificadas» y no suman a totales, metas ni rachas.
- Un mismo instante no cuenta dos veces, solo se permite una ventana abierta y los cambios de reloj se señalan.

### Limitaciones

No detecta distracciones con el equipo en uso, simuladores de ratón ni ediciones manuales de `data.json`.

## Datos y privacidad

Toda la información se guarda localmente en la carpeta `data/`, junto al programa (`settings.json` y `data.json`, con copia `.bak`). Si no se puede escribir en esa ubicación, se usa `%APPDATA%\StudyVlog`.

La carpeta `data/` está excluida del repositorio mediante `.gitignore`.

## Estructura del proyecto

```text
VlogStudy-App/
├── main.py              Punto de entrada
├── StudyVlog.pyw        Punto de entrada sin consola
├── requirements.txt     Dependencias
├── studyvlog/           Código de la aplicación
│   ├── app.py           Ventana principal
│   ├── timeengine.py    Motor de tiempo de las sesiones
│   ├── stats.py         Cálculo de estadísticas
│   ├── storage.py       Persistencia de datos
│   ├── charts.py        Gráficas
│   ├── widgets.py       Componentes de interfaz
│   ├── theme.py         Colores y tema
│   ├── activity.py      Detección de inactividad
│   ├── util.py          Formato de fechas y duraciones
│   └── views/           Pantallas
├── tests/               Pruebas unitarias
└── legacy_tk/           Interfaz Tkinter anterior (archivada, no se usa)
```

## Pruebas

```bash
python -m unittest discover -s tests
```
