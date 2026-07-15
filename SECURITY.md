# Seguridad

## Alcance soportado

Tubo Local acepta URLs HTTP o HTTPS únicamente de los hosts previstos de YouTube y las normaliza a HTTPS. No admite credenciales, cookies, archivos locales, proxies, plugins, comandos posteriores a la descarga ni configuraciones globales de `yt-dlp`.

No intenta evitar DRM, bloqueos geográficos, membresías, alquileres ni verificaciones de cuenta.

## Actualizaciones

El motor se descarga solamente desde `yt-dlp/yt-dlp-nightly-builds`. La firma GPG y el SHA-256 son obligatorios. Una actualización fallida no reemplaza el ejecutable existente.

## Datos sensibles

No se almacenan contraseñas ni cookies. El historial contiene títulos, URLs, estados y rutas locales. El archivo de ajustes usa permisos `0600`.

Los logs pueden contener identificadores y mensajes devueltos por YouTube. Se guardan localmente, rotan a 2 MB y no se envían a ningún servicio.

## Informar de un problema

No publiques rutas privadas, historial completo ni enlaces sensibles. Conserva el log local y comparte únicamente el fragmento necesario para reproducir el fallo.
