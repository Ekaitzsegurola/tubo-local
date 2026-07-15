from __future__ import annotations

import logging
import logging.handlers
import subprocess
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from .constants import (
    APP_ID,
    APP_NAME,
    LOG_BACKUP_COUNT,
    LOG_MAX_BYTES,
    UPDATE_INTERVAL_SECONDS,
    VERSION,
)
from .engine import YtDlpEngine
from .models import ManagerEvent, MediaInfo, PlaylistInfo
from .paths import AppPaths
from .queue import DownloadManager
from .runtime import dependency_report
from .storage import HistoryRepository, SettingsStore
from .thumbnails import ThumbnailCache
from .ui import MainWindow
from .updater import EngineUpdater, UpdateError, UpdateInfo, is_newer
from .url_utils import NormalizedURL


LOGGER = logging.getLogger(__name__)


def configure_logging(paths: AppPaths, debug: bool = False) -> None:
    paths.state_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s",
        "%Y-%m-%d %H:%M:%S",
    )
    file_handler = logging.handlers.RotatingFileHandler(
        paths.log_file,
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)
    if debug:
        stream = logging.StreamHandler()
        stream.setFormatter(formatter)
        root.addHandler(stream)


class TuboLocalApplication(Gtk.Application):
    def __init__(self, debug: bool = False) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self.debug = debug
        self.paths = AppPaths.discover()
        self.window: MainWindow | None = None
        self.settings: SettingsStore
        self.repository: HistoryRepository
        self.engine: YtDlpEngine
        self.updater: EngineUpdater
        self.manager: DownloadManager
        self.thumbnail_cache: ThumbnailCache
        self.executor: ThreadPoolExecutor
        self._shutdown_started = False
        self._engine_offer_shown = False

        self.add_main_option(
            "version",
            ord("v"),
            GLib.OptionFlags.NONE,
            GLib.OptionArg.NONE,
            "Muestra la versión",
            None,
        )
        self.add_main_option(
            "debug",
            0,
            GLib.OptionFlags.NONE,
            GLib.OptionArg.NONE,
            "Activa logs detallados",
            None,
        )
        self.add_main_option(
            "quit",
            ord("q"),
            GLib.OptionFlags.NONE,
            GLib.OptionArg.NONE,
            "Cierra una instancia abierta",
            None,
        )

    def do_handle_local_options(self, options: GLib.VariantDict) -> int:
        if options.contains("version"):
            print(f"{APP_NAME} {VERSION}")
            return 0
        if options.contains("debug"):
            self.debug = True
        return -1

    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        self.paths.ensure_runtime_dirs()
        configure_logging(self.paths, self.debug)
        LOGGER.info("Iniciando %s %s", APP_NAME, VERSION)
        Gtk.Window.set_default_icon_name(APP_ID)
        self.settings = SettingsStore.for_paths(self.paths)
        self.repository = HistoryRepository(self.paths.database)
        report = dependency_report()
        self.engine = YtDlpEngine(self.paths.engine_binary, report)
        self.updater = EngineUpdater(self.paths.engine_binary, python_path=report.python)
        self.thumbnail_cache = ThumbnailCache(self.paths.thumbnail_dir)
        self.executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tubo-local")
        self.manager = DownloadManager(self.engine, self.repository)
        self.manager.subscribe(self._manager_event)
        self._load_css()
        self._install_actions()

    def _load_css(self) -> None:
        provider = Gtk.CssProvider()
        css_path = Path(__file__).parent / "resources" / "style.css"
        try:
            provider.load_from_path(str(css_path))
            screen = Gdk.Screen.get_default()
            if screen is not None:
                Gtk.StyleContext.add_provider_for_screen(
                    screen,
                    provider,
                    Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
                )
        except GLib.Error:
            LOGGER.exception("No se pudo cargar el estilo")

    def _install_actions(self) -> None:
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda _action, _parameter: self.request_close(self.window))
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Primary>q"])

    def do_activate(self) -> None:
        if self.window is None:
            self.window = MainWindow(self)
        self.window.present()
        if not self.paths.engine_binary.is_file() and not self._engine_offer_shown:
            self._engine_offer_shown = True
            GLib.idle_add(self._offer_engine_install)
        elif not self.engine.report.ready:
            GLib.idle_add(
                self.window.show_error,
                "Faltan componentes del sistema",
                " ".join(self.engine.report.problems),
            )
        else:
            self.check_for_updates(manual=False, parent=self.window)

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        options = command_line.get_options_dict()
        if options.contains("quit"):
            if self.window:
                self._shutdown_and_quit()
            else:
                self.quit()
            return 0
        self.activate()
        arguments = [str(value) for value in command_line.get_arguments()[1:]]
        arguments = [value for value in arguments if not value.startswith("-")]
        if arguments and self.window:
            self.window.ingest_text("\n".join(arguments), analyze=True)
        return 0

    def analyze_async(
        self,
        source: NormalizedURL,
        on_success: Callable[[MediaInfo | PlaylistInfo], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        future = self.executor.submit(self.engine.analyze, source)

        def done(completed: Future[MediaInfo | PlaylistInfo]) -> None:
            try:
                result = completed.result()
            except Exception as exc:
                GLib.idle_add(self._call_and_remove, on_error, exc)
            else:
                GLib.idle_add(self._call_and_remove, on_success, result)

        future.add_done_callback(done)

    @staticmethod
    def _call_and_remove(callback: Callable, *args: object) -> bool:
        callback(*args)
        return GLib.SOURCE_REMOVE

    def load_thumbnail(
        self,
        url: str,
        image: Gtk.Image,
        width: int,
        height: int,
    ) -> None:
        if not url:
            return
        future = self.executor.submit(self.thumbnail_cache.fetch, url)

        def done(completed: Future[Path | None]) -> None:
            try:
                path = completed.result()
            except Exception:
                LOGGER.exception("No se pudo cargar una miniatura")
                return
            if path:
                GLib.idle_add(self._set_thumbnail, image, path, width, height)

        future.add_done_callback(done)

    @staticmethod
    def _set_thumbnail(
        image: Gtk.Image, path: Path, width: int, height: int
    ) -> bool:
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                str(path), width, height, preserve_aspect_ratio=True
            )
            image.set_from_pixbuf(pixbuf)
        except GLib.Error:
            pass
        return GLib.SOURCE_REMOVE

    def _manager_event(self, event: ManagerEvent) -> None:
        GLib.idle_add(self._handle_manager_event, event)

    def _handle_manager_event(self, event: ManagerEvent) -> bool:
        if self.window:
            self.window.refresh_jobs()
        if event.kind == "completed" and event.payload.get("job_status") == "completed":
            job = self.repository.get_job(event.job_id)
            if job:
                notification = Gio.Notification.new("Descarga completada")
                notification.set_body(job.title)
                notification.set_icon(Gio.ThemedIcon.new("folder-download-symbolic"))
                self.send_notification(f"completed-{job.id}", notification)
        elif event.kind == "failed":
            job = self.repository.get_job(event.job_id)
            if job and self.window:
                self.window.show_notice(job.error_message or "Una descarga ha fallado.", error=True)
        return GLib.SOURCE_REMOVE

    def check_for_updates(self, manual: bool, parent: Gtk.Window | None = None) -> None:
        if not manual and not bool(self.settings.get("check_updates")):
            return
        now = int(time.time())
        last_check = int(self.settings.get("last_update_check", 0) or 0)
        if not manual and now - last_check < UPDATE_INTERVAL_SECONDS:
            return
        etag = "" if manual else str(self.settings.get("update_etag", ""))
        future = self.executor.submit(self.updater.check, etag)

        def done(completed: Future) -> None:
            try:
                check = completed.result()
            except UpdateError as exc:
                if manual:
                    GLib.idle_add(self._show_update_error, parent, str(exc))
                else:
                    LOGGER.info("Comprobación de actualizaciones omitida: %s", exc)
                return
            self.settings.update(
                last_update_check=now,
                update_etag=check.etag or etag,
            )
            current = self.updater.current_version()
            info = check.info
            if info and (not current or is_newer(info.version, current)):
                dismissed = str(self.settings.get("dismissed_engine_version", ""))
                if manual or dismissed != info.version:
                    GLib.idle_add(self._show_update_info, info)
            elif manual:
                GLib.idle_add(self._show_up_to_date, parent, current)

        future.add_done_callback(done)

    def _show_update_info(self, info: UpdateInfo) -> bool:
        if self.window:
            self.window.show_update(info)
            self.window.show_notice(f"Motor {info.version} disponible.")
        return GLib.SOURCE_REMOVE

    def _show_up_to_date(self, parent: Gtk.Window | None, version: str) -> bool:
        target = self.window or parent
        if target and isinstance(target, MainWindow):
            target.show_notice(f"El motor {version or 'instalado'} ya está actualizado.")
        elif self.window:
            self.window.show_notice(f"El motor {version or 'instalado'} ya está actualizado.")
        return GLib.SOURCE_REMOVE

    def _show_update_error(self, parent: Gtk.Window | None, message: str) -> bool:
        if self.window:
            self.window.show_error("No se pudo comprobar la actualización", message)
        return GLib.SOURCE_REMOVE

    def confirm_and_install_update(self, info: UpdateInfo, parent: Gtk.Window) -> None:
        if self.manager.active:
            if self.window:
                self.window.show_error(
                    "Hay una descarga activa",
                    "Pausa o termina la descarga antes de actualizar el motor.",
                )
            return
        dialog = Gtk.MessageDialog(
            transient_for=parent,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text=f"Actualizar el motor a {info.version}",
        )
        dialog.format_secondary_text(
            "Se descargará desde el repositorio oficial de yt-dlp y se verificarán su firma y SHA-256."
        )
        dialog.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Actualizar", Gtk.ResponseType.OK)
        response = dialog.run()
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            self._install_update_async(info)

    def _install_update_async(self, info: UpdateInfo) -> None:
        if self.window:
            self.window.show_notice("Descargando y verificando el motor...")
        future = self.executor.submit(self.updater.install, info)

        def done(completed: Future[str]) -> None:
            try:
                version = completed.result()
            except UpdateError as exc:
                GLib.idle_add(self._show_update_error, self.window, str(exc))
                return
            self.settings.update(dismissed_engine_version="")
            GLib.idle_add(self._update_installed, version)

        future.add_done_callback(done)

    def _update_installed(self, version: str) -> bool:
        if self.window:
            self.window.downloads_page.update_banner.set_reveal_child(False)
            self.window.show_notice(f"Motor {version} instalado y verificado.")
        return GLib.SOURCE_REMOVE

    def _offer_engine_install(self) -> bool:
        if not self.window:
            return GLib.SOURCE_REMOVE
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.NONE,
            text="Instalar el motor de descarga",
        )
        dialog.format_secondary_text(
            "Tubo Local descargará el ejecutable pequeño oficial de yt-dlp, verificará su firma GPG y lo guardará solo para tu usuario."
        )
        dialog.add_buttons("Ahora no", Gtk.ResponseType.CANCEL, "Instalar", Gtk.ResponseType.OK)
        response = dialog.run()
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            future = self.executor.submit(self.updater.check)

            def checked(completed: Future) -> None:
                try:
                    check = completed.result()
                    if check.info is None:
                        raise UpdateError("No se encontró una publicación del motor.")
                except UpdateError as exc:
                    GLib.idle_add(self._show_update_error, self.window, str(exc))
                else:
                    GLib.idle_add(self._install_checked_update, check.info)

            future.add_done_callback(checked)
        return GLib.SOURCE_REMOVE

    def _install_checked_update(self, info: UpdateInfo) -> bool:
        self._install_update_async(info)
        return GLib.SOURCE_REMOVE

    def open_path(self, path: Path) -> None:
        target = path.expanduser()
        if target.is_file():
            target = target.parent
        if not target.exists():
            existing = Path(self.settings.get("output_dir")).expanduser()
            while not existing.exists() and existing != existing.parent:
                existing = existing.parent
            target = existing
        try:
            subprocess.Popen(
                ["xdg-open", str(target)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            if self.window:
                self.window.show_error("No se pudo abrir la carpeta", str(exc))

    def request_close(self, parent: Gtk.Window | None) -> bool:
        if self._shutdown_started:
            return True
        if self.manager.active and parent:
            dialog = Gtk.MessageDialog(
                transient_for=parent,
                modal=True,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.NONE,
                text="Hay una descarga activa",
            )
            dialog.format_secondary_text(
                "Si cierras ahora, la descarga se detendrá y el archivo parcial quedará listo para reanudar."
            )
            dialog.add_buttons(
                "Seguir descargando",
                Gtk.ResponseType.CANCEL,
                "Cerrar y detener",
                Gtk.ResponseType.OK,
            )
            response = dialog.run()
            dialog.destroy()
            if response != Gtk.ResponseType.OK:
                return True
        self._shutdown_and_quit()
        return True

    def _shutdown_and_quit(self) -> None:
        if self._shutdown_started:
            return
        self._shutdown_started = True
        self.manager.shutdown()
        self.quit()

    def do_shutdown(self) -> None:
        if hasattr(self, "manager") and not self._shutdown_started:
            self._shutdown_started = True
            self.manager.shutdown()
        if hasattr(self, "executor"):
            self.executor.shutdown(wait=False, cancel_futures=True)
        LOGGER.info("Tubo Local cerrado")
        Gtk.Application.do_shutdown(self)
