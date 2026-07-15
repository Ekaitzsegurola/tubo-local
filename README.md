# Tubo Local

Tubo Local es una aplicación nativa para Ubuntu que descarga vídeos y audio públicos de YouTube directamente en tu equipo. No abre páginas intermediarias, no muestra publicidad, no pide cuentas y no envía telemetría.

## Qué incluye

- Vídeos, Shorts, YouTube Music y playlists públicas.
- MP4 compatible hasta 1080p como ajuste inicial.
- MP4 720p, MP4 480p, máxima calidad, M4A y MP3.
- Previsualización y selección individual de vídeos en playlists.
- Cola secuencial, progreso, velocidad, tiempo restante, pausa y reanudación.
- Historial local con reintento y acceso rápido a la carpeta final.
- Recuperación de archivos `.part` después de detener o cerrar la aplicación.
- Actualizaciones de `yt-dlp` confirmadas por el usuario y verificadas con GPG y SHA-256.

## Requisitos

El proyecto está preparado y probado para Ubuntu 22.04 x86_64 con:

- `/usr/bin/python3` 3.10 o posterior para GTK. El motor selecciona automáticamente un Python más reciente gestionado por `uv` cuando está disponible.
- GTK 3 y PyGObject (`python3-gi`, `gir1.2-gtk-3.0`).
- FFmpeg y ffprobe.
- Node 22 o Deno 2.3. Tubo Local encuentra instalaciones de Node dentro de NVM aunque el lanzador de GNOME no herede el `PATH` de la terminal.
- GnuPG para verificar el motor.

En el equipo para el que se creó el proyecto estos componentes ya están disponibles.

## Instalación

Desde la raíz del repositorio:

```bash
./scripts/install.sh
```

El instalador trabaja únicamente dentro de tu usuario:

- Copia la aplicación a `~/.local/lib/tubo-local`.
- Crea `~/.local/bin/tubo-local`.
- Añade Tubo Local al menú de aplicaciones de GNOME.
- Descarga el ejecutable ligero oficial de `yt-dlp` y verifica su firma.

Para instalar sin abrir la ventana al terminar:

```bash
./scripts/install.sh --no-start
```

También puedes ejecutar la versión de desarrollo:

```bash
make run
```

## Uso

1. Abre **Tubo Local** desde el menú de GNOME.
2. Pega o arrastra un enlace público.
3. Pulsa **Analizar**.
4. Elige vídeo o audio, formato y carpeta.
5. Para una playlist, selecciona los vídeos que quieras.
6. Añade la descarga a la cola.

También se puede abrir desde la terminal:

```bash
tubo-local
tubo-local 'https://www.youtube.com/watch?v=VIDEO_ID'
tubo-local --version
```

`Ctrl+Q` cierra la aplicación. Si hay una descarga activa, Tubo Local pregunta antes de detenerla.

## Datos y privacidad

La aplicación no usa servidor local, cookies, credenciales ni analítica. Las conexiones se limitan a:

- YouTube y sus servidores de miniaturas.
- GitHub, una vez al día como máximo, para consultar actualizaciones del motor cuando esa opción está activada.

Rutas utilizadas:

| Tipo | Ruta |
| --- | --- |
| Vídeos | La carpeta elegida; por defecto `~/Descargas/Tubo Local` |
| Historial | `$XDG_DATA_HOME/tubo-local/history.sqlite3` |
| Ajustes | `$XDG_CONFIG_HOME/tubo-local/settings.json` |
| Logs | `$XDG_STATE_HOME/tubo-local/tubo-local.log` |
| Miniaturas | `$XDG_CACHE_HOME/tubo-local/thumbnails` |

Las variables XDG usan sus rutas estándar cuando no están definidas.

## Actualizaciones

`yt-dlp` cambia con frecuencia porque YouTube también cambia. Tubo Local usa el canal `nightly`, recomendado por el propio proyecto para usuarios habituales.

La aplicación consulta la publicación oficial, muestra un aviso y solo descarga después de tu confirmación. Antes de reemplazar el motor:

1. Verifica la firma GPG de `SHA2-256SUMS` con una huella fijada.
2. Verifica el SHA-256 del ejecutable.
3. Comprueba que el ejecutable responde con una versión válida.
4. Conserva una copia `.previous` y realiza un reemplazo atómico.

Desde la terminal también puedes actualizarlo:

```bash
./scripts/fetch-engine.sh
```

## Desinstalación

```bash
./scripts/uninstall.sh
```

Esto elimina la aplicación, pero conserva historial y ajustes. Para borrar también esos datos:

```bash
./scripts/uninstall.sh --purge
```

Ninguna modalidad toca los vídeos descargados.

## Desarrollo y pruebas

```bash
make test
make check
```

La suite normal no descarga contenido ni necesita red. La integración real se comprueba manualmente con un vídeo abierto de Blender Foundation referenciado en los ejemplos de `yt-dlp`.

La arquitectura se documenta en [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) y la política de seguridad en [SECURITY.md](SECURITY.md).

## Problemas habituales

### YouTube pide iniciar sesión

Tubo Local no accede a cuentas ni extrae cookies. Si YouTube exige verificar una sesión para un vídeo concreto, la aplicación mostrará esa limitación. Actualiza el motor y vuelve a intentarlo; si la exigencia continúa, ese contenido queda fuera del alcance de esta versión.

### No hay formato MP4 compatible

Prueba **Máxima calidad disponible**. Algunos vídeos antiguos o inusuales no ofrecen H.264 y AAC.

### La descarga se interrumpió

Pulsa **Reintentar**. `yt-dlp` reutilizará el archivo `.part` siempre que siga en la carpeta de destino.

### Falta espacio

La interfaz muestra el espacio libre y bloquea el inicio por debajo de 100 MB. Los vídeos de máxima calidad pueden ocupar varios gigabytes.

## Uso responsable

Tubo Local no está afiliado a YouTube. Utilízalo únicamente para contenido propio, con licencia, autorizado por el titular o cuya descarga permita la ley aplicable. Las condiciones de YouTube restringen las descargas que no estén autorizadas por el servicio, por los titulares o por la ley.

## Licencia

El código de Tubo Local se distribuye bajo licencia MIT. El motor se descarga por separado desde su publicación oficial y conserva sus propias licencias. Consulta [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
