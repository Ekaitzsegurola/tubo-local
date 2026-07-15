# Arquitectura de Tubo Local

## Componentes

Tubo Local separa la interfaz del proceso que accede a YouTube:

```text
GTK
  -> validación y normalización de URL
  -> análisis JSON con yt-dlp
  -> creación de trabajo e ítems en SQLite
  -> cola FIFO
  -> proceso yt-dlp aislado
  -> FFmpeg
  -> archivo final
```

- `ui.py` contiene ventanas y widgets GTK. Solo toca GTK desde el hilo principal.
- `engine.py` construye listas de argumentos, analiza JSON y convierte eventos estructurados en progreso.
- `queue.py` ejecuta un ítem a la vez y controla el grupo de procesos.
- `storage.py` mantiene ajustes JSON e historial SQLite.
- `updater.py` consulta, verifica e instala el motor oficial.
- `runtime.py` localiza FFmpeg, un Python moderno para el motor y runtimes JavaScript, incluidas instalaciones gestionadas por `uv` y NVM.

## Límites de confianza

La URL del usuario nunca llega a una shell. Se valida antes del análisis, se transforma en una URL canónica y se pasa como un único argumento después de `--`.

Cada ejecución añade:

- `--ignore-config`, para no heredar configuraciones externas.
- `--no-plugin-dirs`, para no cargar plugins del usuario.
- `--no-js-runtimes` y un runtime explícito conocido.
- Una ruta explícita a FFmpeg.

La salida humana de `yt-dlp` se conserva únicamente para diagnóstico. La aplicación consume `--dump-single-json`, `--progress-template` y `--print` con prefijos propios.

## Cola y procesos

Una descarga corresponde a un `job`. Una playlist contiene varios `items`. Cada ítem se ejecuta por separado para que un vídeo eliminado no bloquee el resto.

Estados persistidos:

```text
queued -> downloading -> postprocessing -> completed
                     -> paused -> downloading
                     -> failed
                     -> interrupted -> queued al reintentar
```

`yt-dlp` y sus hijos arrancan en un grupo de procesos nuevo. En Ubuntu:

- Pausa: `SIGSTOP` al grupo.
- Reanudación: `SIGCONT`.
- Detención: `SIGINT`, conservando `.part`.
- Cierre forzado tras espera: `SIGTERM`.

La cola es secuencial para limitar ancho de banda, uso de CPU y conflictos de postprocesado.

## Persistencia

SQLite utiliza claves foráneas, WAL, tiempo de espera y `PRAGMA user_version`. La versión inicial contiene tablas `jobs` e `items`.

Al arrancar, cualquier estado activo dejado por un cierre inesperado cambia a `interrupted`. Los trabajos en cola no empiezan solos después de reiniciar; el usuario decide cuándo reintentarlos.

Los ajustes se escriben a un archivo temporal con permisos `0600` y se reemplazan de forma atómica.

## Actualizador

El actualizador consulta `yt-dlp/yt-dlp-nightly-builds` mediante la API de GitHub, usando ETag y un intervalo mínimo de 24 horas.

La instalación se realiza en el mismo sistema de archivos que el destino:

1. Descarga ejecutable, checksums y firma a un directorio temporal.
2. Importa únicamente la clave incluida en los recursos.
3. Comprueba la huella `AC0CBBE6848D6A873464AF4E57CF65933B5A7581`.
4. Verifica firma y SHA-256.
5. Ejecuta `--version` con el Python moderno seleccionado para el motor.
6. Guarda el motor anterior y usa `os.replace`.

Una rotación futura de la clave debe llegar como actualización revisada del repositorio. La aplicación nunca confía automáticamente en una clave nueva.

## Hilos

- GTK y cambios visuales: hilo principal.
- Análisis, miniaturas y actualizaciones: `ThreadPoolExecutor`.
- Descargas: un hilo dedicado con un proceso por ítem.
- SQLite: conexiones cortas por operación, aptas para los dos hilos que escriben.

Las devoluciones hacia GTK pasan por `GLib.idle_add`.
