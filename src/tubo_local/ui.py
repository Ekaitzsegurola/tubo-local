from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from .formatting import STATUS_LABELS, disk_free, format_bytes, format_duration, format_eta
from .models import (
    DownloadJob,
    DownloadMode,
    FormatPreset,
    JobStatus,
    MediaInfo,
    PlaylistInfo,
)
from .presets import definition_for, presets_for_mode
from .updater import UpdateInfo
from .url_utils import URLValidationError, extract_youtube_urls


def add_class(widget: Gtk.Widget, class_name: str) -> None:
    widget.get_style_context().add_class(class_name)


def icon_button(icon_name: str, tooltip: str) -> Gtk.Button:
    button = Gtk.Button.new_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
    button.set_tooltip_text(tooltip)
    return button


def text_label(text: str = "", css_class: str = "", wrap: bool = False) -> Gtk.Label:
    label = Gtk.Label(label=text, xalign=0)
    label.set_line_wrap(wrap)
    label.set_selectable(False)
    if css_class:
        add_class(label, css_class)
    return label


def existing_ancestor(path: Path) -> Path:
    candidate = path.expanduser()
    while not candidate.exists() and candidate != candidate.parent:
        candidate = candidate.parent
    return candidate


class DestinationButton(Gtk.Button):
    def __init__(self, parent: Gtk.Window, initial: Path) -> None:
        super().__init__()
        self.parent_window = parent
        self.path = initial
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        image = Gtk.Image.new_from_icon_name("folder-symbolic", Gtk.IconSize.BUTTON)
        self.label = Gtk.Label(xalign=0)
        self.label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.label.set_max_width_chars(28)
        box.pack_start(image, False, False, 0)
        box.pack_start(self.label, True, True, 0)
        self.add(box)
        self._refresh()
        self.connect("clicked", self._choose)

    def _refresh(self) -> None:
        self.label.set_text(str(self.path))
        self.set_tooltip_text(str(self.path))

    def _choose(self, _button: Gtk.Button) -> None:
        dialog = Gtk.FileChooserDialog(
            title="Elegir carpeta de destino",
            transient_for=self.parent_window,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        dialog.add_buttons(
            "Cancelar",
            Gtk.ResponseType.CANCEL,
            "Elegir carpeta",
            Gtk.ResponseType.OK,
        )
        dialog.set_current_folder(str(existing_ancestor(self.path)))
        response = dialog.run()
        if response == Gtk.ResponseType.OK:
            filename = dialog.get_filename()
            if filename:
                self.path = Path(filename)
                self._refresh()
        dialog.destroy()


class PlaylistSelectionDialog(Gtk.Dialog):
    def __init__(self, parent: Gtk.Window, playlist: PlaylistInfo) -> None:
        super().__init__(
            title=f"Elegir vídeos de {playlist.title}",
            transient_for=parent,
            modal=True,
        )
        self.playlist = playlist
        self.set_default_size(720, 580)
        self.add_buttons(
            "Cancelar",
            Gtk.ResponseType.CANCEL,
            "Añadir selección",
            Gtk.ResponseType.OK,
        )
        self.set_default_response(Gtk.ResponseType.OK)
        area = self.get_content_area()
        area.set_spacing(12)
        area.set_border_width(16)

        title = text_label(playlist.title, "tubo-title")
        area.pack_start(title, False, False, 0)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text("Buscar en la playlist")
        self.search.set_hexpand(True)
        select_all = Gtk.Button(label="Seleccionar todo")
        select_none = Gtk.Button(label="Quitar seleccion")
        controls.pack_start(self.search, True, True, 0)
        controls.pack_start(select_all, False, False, 0)
        controls.pack_start(select_none, False, False, 0)
        area.pack_start(controls, False, False, 0)

        self.selection_label = text_label()
        add_class(self.selection_label, "tubo-muted")
        area.pack_start(self.selection_label, False, False, 0)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        scroll.add(self.listbox)
        area.pack_start(scroll, True, True, 0)

        self.checks: list[tuple[Gtk.ListBoxRow, Gtk.CheckButton, str, int]] = []
        for entry in playlist.entries:
            row = Gtk.ListBoxRow()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            box.set_border_width(8)
            check = Gtk.CheckButton()
            check.set_active(True)
            number = text_label(f"{entry.position:03d}", "tubo-muted")
            number.set_width_chars(4)
            label = text_label(entry.title)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_hexpand(True)
            duration = text_label(format_duration(entry.duration), "tubo-muted")
            box.pack_start(check, False, False, 0)
            box.pack_start(number, False, False, 0)
            box.pack_start(label, True, True, 0)
            box.pack_end(duration, False, False, 0)
            row.add(box)
            self.listbox.add(row)
            self.checks.append((row, check, entry.title.casefold(), entry.position))
            check.connect("toggled", lambda _check: self._update_count())

        self.search.connect("search-changed", self._filter)
        select_all.connect("clicked", lambda _button: self._set_all(True))
        select_none.connect("clicked", lambda _button: self._set_all(False))
        self._update_count()
        self.show_all()

    def _filter(self, _entry: Gtk.SearchEntry) -> None:
        query = self.search.get_text().strip().casefold()
        for row, _check, title, _position in self.checks:
            row.set_visible(not query or query in title)

    def _set_all(self, active: bool) -> None:
        for row, check, _title, _position in self.checks:
            if row.get_visible():
                check.set_active(active)
        self._update_count()

    def _update_count(self) -> None:
        count = sum(check.get_active() for _row, check, _title, _position in self.checks)
        self.selection_label.set_text(f"{count} de {len(self.checks)} vídeos seleccionados")
        self.set_response_sensitive(Gtk.ResponseType.OK, count > 0)

    def selected_positions(self) -> set[int]:
        return {
            position
            for _row, check, _title, position in self.checks
            if check.get_active()
        }


class AnalysisCard(Gtk.ListBoxRow):
    def __init__(
        self,
        window: "MainWindow",
        result: MediaInfo | PlaylistInfo,
        on_added: Callable[["AnalysisCard"], None],
    ) -> None:
        super().__init__()
        self.window = window
        self.application = window.application
        self.result = result
        self.on_added = on_added
        self.destination = Path(self.application.settings.get("output_dir"))

        panel = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        panel.set_border_width(12)
        add_class(panel, "tubo-panel")
        self.add(panel)

        self.thumbnail = Gtk.Image.new_from_icon_name(
            "video-x-generic-symbolic", Gtk.IconSize.DIALOG
        )
        self.thumbnail.set_size_request(160, 90)
        add_class(self.thumbnail, "tubo-thumbnail")
        panel.pack_start(self.thumbnail, False, False, 0)
        self.application.load_thumbnail(
            getattr(result, "thumbnail_url", ""), self.thumbnail, 160, 90
        )

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        content.set_hexpand(True)
        panel.pack_start(content, True, True, 0)

        title = text_label(result.title, "tubo-section-title")
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.set_tooltip_text(result.title)
        content.pack_start(title, False, False, 0)
        if isinstance(result, PlaylistInfo):
            detail_text = f"Playlist con {len(result.entries)} vídeos"
            if result.uploader:
                detail_text += f" | {result.uploader}"
        else:
            detail_text = format_duration(result.duration)
            if result.uploader:
                detail_text += f" | {result.uploader}"
        content.pack_start(text_label(detail_text, "tubo-muted"), False, False, 0)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        content.pack_start(controls, False, False, 0)

        self.mode_combo = Gtk.ComboBoxText()
        self.mode_combo.append(DownloadMode.VIDEO.value, "Video")
        self.mode_combo.append(DownloadMode.AUDIO.value, "Solo audio")
        self.mode_combo.set_active_id(DownloadMode.VIDEO.value)
        self.mode_combo.connect("changed", self._mode_changed)
        controls.pack_start(self.mode_combo, False, False, 0)

        self.preset_combo = Gtk.ComboBoxText()
        self.preset_combo.set_hexpand(True)
        controls.pack_start(self.preset_combo, True, True, 0)

        self.destination_button = DestinationButton(window, self.destination)
        controls.pack_start(self.destination_button, False, False, 0)

        add_button = Gtk.Button(
            label="Elegir vídeos" if isinstance(result, PlaylistInfo) else "Añadir a la cola"
        )
        add_class(add_button, "suggested-action")
        add_button.connect("clicked", self._add)
        controls.pack_start(add_button, False, False, 0)
        self._populate_presets(DownloadMode.VIDEO)

    def _mode_changed(self, combo: Gtk.ComboBoxText) -> None:
        mode = DownloadMode(combo.get_active_id() or DownloadMode.VIDEO.value)
        self._populate_presets(mode)

    def _populate_presets(self, mode: DownloadMode) -> None:
        self.preset_combo.remove_all()
        for definition in presets_for_mode(mode):
            self.preset_combo.append(definition.preset.value, definition.label)
        setting = "last_video_preset" if mode == DownloadMode.VIDEO else "last_audio_preset"
        preferred = str(self.application.settings.get(setting))
        valid = {definition.preset.value for definition in presets_for_mode(mode)}
        self.preset_combo.set_active_id(preferred if preferred in valid else next(iter(valid)))

    def _add(self, _button: Gtk.Button) -> None:
        preset_value = self.preset_combo.get_active_id()
        if not preset_value:
            return
        preset = FormatPreset(preset_value)
        destination = self.destination_button.path
        try:
            if isinstance(self.result, PlaylistInfo):
                dialog = PlaylistSelectionDialog(self.window, self.result)
                response = dialog.run()
                selected = dialog.selected_positions()
                dialog.destroy()
                if response != Gtk.ResponseType.OK:
                    return
                self.application.manager.add_playlist(
                    self.result, selected, preset, destination
                )
            else:
                self.application.manager.add_video(self.result, preset, destination)
        except ValueError as exc:
            self.window.show_error("No se pudo crear la descarga", str(exc))
            return

        definition = definition_for(preset)
        setting = (
            "last_video_preset"
            if definition.mode == DownloadMode.VIDEO
            else "last_audio_preset"
        )
        self.application.settings.update(
            output_dir=str(destination),
            **{setting: preset.value},
        )
        self.window.show_notice("Descarga añadida a la cola.")
        self.on_added(self)


class UpdateBanner(Gtk.Revealer):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__()
        self.window = window
        self.info: UpdateInfo | None = None
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        add_class(box, "tubo-update")
        self.label = text_label()
        self.label.set_hexpand(True)
        update_button = Gtk.Button(label="Actualizar motor")
        dismiss_button = icon_button("window-close-symbolic", "Ocultar aviso")
        box.pack_start(self.label, True, True, 0)
        box.pack_start(update_button, False, False, 0)
        box.pack_start(dismiss_button, False, False, 0)
        self.add(box)
        update_button.connect("clicked", self._update)
        dismiss_button.connect("clicked", self._dismiss)

    def show_update(self, info: UpdateInfo) -> None:
        self.info = info
        self.label.set_text(f"Hay una versión nueva del motor: {info.version}")
        self.set_reveal_child(True)

    def _update(self, _button: Gtk.Button) -> None:
        if self.info:
            self.window.application.confirm_and_install_update(self.info, self.window)

    def _dismiss(self, _button: Gtk.Button) -> None:
        if self.info:
            self.window.application.settings.update(
                dismissed_engine_version=self.info.version
            )
        self.set_reveal_child(False)


class JobRow(Gtk.ListBoxRow):
    def __init__(self, window: "MainWindow", job: DownloadJob, history: bool = False) -> None:
        super().__init__()
        self.window = window
        self.job = job
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        add_class(root, "tubo-row")
        self.add(root)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        root.pack_start(top, False, False, 0)
        title = text_label(job.title, "tubo-section-title")
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.set_tooltip_text(job.title)
        title.set_hexpand(True)
        top.pack_start(title, True, True, 0)

        status = text_label(STATUS_LABELS[job.status], "tubo-status")
        top.pack_start(status, False, False, 0)

        details: list[str] = [definition_for(job.preset).label]
        if job.item_count > 1:
            details.append(f"{job.completed_count} de {job.item_count} completados")
        active_item = next(
            (
                item
                for item in job.items
                if item.status in {JobStatus.DOWNLOADING, JobStatus.PAUSED, JobStatus.POSTPROCESSING}
            ),
            None,
        )
        if active_item and active_item.speed:
            details.append(f"{format_bytes(active_item.speed)}/s")
        if active_item and active_item.eta is not None:
            details.append(f"faltan {format_eta(active_item.eta)}")
        root.pack_start(text_label(" | ".join(details), "tubo-muted"), False, False, 0)

        if job.status in {
            JobStatus.QUEUED,
            JobStatus.DOWNLOADING,
            JobStatus.PAUSED,
            JobStatus.POSTPROCESSING,
        } or job.progress > 0:
            progress = Gtk.ProgressBar()
            progress.set_fraction(max(0.0, min(1.0, job.progress)))
            if job.status == JobStatus.QUEUED:
                progress.set_text("En espera")
                progress.set_show_text(True)
            root.pack_start(progress, False, False, 0)

        if job.error_message:
            error = text_label(job.error_message, "tubo-error", wrap=True)
            root.pack_start(error, False, False, 0)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        root.pack_start(actions, False, False, 0)
        is_current = self.window.application.manager.current_job_id == job.id
        if is_current and job.status == JobStatus.PAUSED:
            resume = Gtk.Button(label="Reanudar")
            resume.connect("clicked", lambda _button: self.window.application.manager.resume_current())
            actions.pack_start(resume, False, False, 0)
        elif is_current and job.status in {JobStatus.DOWNLOADING, JobStatus.POSTPROCESSING}:
            pause = Gtk.Button(label="Pausar")
            pause.connect("clicked", lambda _button: self.window.application.manager.pause_current())
            actions.pack_start(pause, False, False, 0)
        if is_current:
            stop = Gtk.Button(label="Detener")
            stop.connect("clicked", lambda _button: self.window.application.manager.stop_current())
            actions.pack_start(stop, False, False, 0)
        if job.status in {JobStatus.FAILED, JobStatus.INTERRUPTED, JobStatus.CANCELLED}:
            retry = Gtk.Button(label="Reintentar")
            retry.connect("clicked", lambda _button: self.window.application.manager.retry_job(job.id))
            actions.pack_start(retry, False, False, 0)
        if job.final_path or job.status == JobStatus.COMPLETED:
            open_button = Gtk.Button(label="Abrir carpeta")
            open_button.connect(
                "clicked",
                lambda _button: self.window.application.open_path(
                    Path(job.final_path or job.output_dir)
                ),
            )
            actions.pack_start(open_button, False, False, 0)
        if history and not is_current and job.status not in {
            JobStatus.QUEUED,
            JobStatus.DOWNLOADING,
            JobStatus.PAUSED,
            JobStatus.POSTPROCESSING,
        }:
            remove = Gtk.Button(label="Quitar del historial")
            remove.connect("clicked", self._remove)
            actions.pack_end(remove, False, False, 0)

    def _remove(self, _button: Gtk.Button) -> None:
        self.window.application.repository.delete_job(self.job.id)
        self.window.refresh_jobs()


class JobsList(Gtk.Box):
    def __init__(self, window: "MainWindow", history: bool = False) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.window = window
        self.history = history
        self.query = ""
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.pack_start(self.listbox, True, True, 0)

    def reload(self) -> None:
        for child in self.listbox.get_children():
            self.listbox.remove(child)
        jobs = self.window.application.repository.list_jobs()
        if self.history:
            jobs = [
                job
                for job in jobs
                if job.status
                in {
                    JobStatus.COMPLETED,
                    JobStatus.FAILED,
                    JobStatus.CANCELLED,
                    JobStatus.INTERRUPTED,
                }
            ]
        if self.query:
            query = self.query.casefold()
            jobs = [job for job in jobs if query in job.title.casefold()]
        if not jobs:
            empty = Gtk.ListBoxRow()
            label = text_label(
                "Todavía no hay descargas en el historial."
                if self.history
                else "La cola está vacía. Pega un enlace para empezar.",
                "tubo-muted",
            )
            label.set_margin_top(28)
            label.set_margin_bottom(28)
            label.set_margin_start(12)
            label.set_margin_end(12)
            empty.add(label)
            self.listbox.add(empty)
        else:
            for job in jobs:
                self.listbox.add(JobRow(self.window, job, self.history))
        self.listbox.show_all()


class DownloadsPage(Gtk.Box):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.window = window
        self.application = window.application
        add_class(self, "tubo-page")

        self.update_banner = UpdateBanner(window)
        self.pack_start(self.update_banner, False, False, 0)

        entry_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        add_class(entry_panel, "tubo-panel")
        self.pack_start(entry_panel, False, False, 0)
        entry_panel.pack_start(text_label("Pega un enlace público", "tubo-title"), False, False, 0)

        entry_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        entry_panel.pack_start(entry_row, False, False, 0)
        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text("https://www.youtube.com/watch?v=...")
        self.entry.set_hexpand(True)
        self.entry.set_activates_default(True)
        analyze = Gtk.Button(label="Analizar")
        add_class(analyze, "suggested-action")
        analyze.connect("clicked", self._analyze)
        self.entry.connect("activate", self._analyze)
        entry_row.pack_start(self.entry, True, True, 0)
        entry_row.pack_start(analyze, False, False, 0)
        self.analyze_button = analyze
        notice = text_label(
            "Sin cuentas ni cookies. Usa solo contenido propio, autorizado o permitido por ley.",
            "tubo-muted",
            wrap=True,
        )
        entry_panel.pack_start(notice, False, False, 0)

        self.analysis_status = text_label()
        self.pack_start(self.analysis_status, False, False, 0)
        self.analysis_list = Gtk.ListBox()
        self.analysis_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.pack_start(self.analysis_list, False, False, 0)

        heading = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        queue_title = text_label("Descargas", "tubo-title")
        self.space_label = text_label("", "tubo-muted")
        heading.pack_start(queue_title, True, True, 0)
        heading.pack_end(self.space_label, False, False, 0)
        self.pack_start(heading, False, False, 0)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        self.jobs = JobsList(window)
        scroll.add(self.jobs)
        self.pack_start(scroll, True, True, 0)
        self.refresh_space()

        targets = [
            Gtk.TargetEntry.new("text/plain", 0, 0),
            Gtk.TargetEntry.new("text/uri-list", 0, 1),
        ]
        self.drag_dest_set(Gtk.DestDefaults.ALL, targets, Gdk.DragAction.COPY)
        self.connect("drag-data-received", self._drop)

    def _drop(
        self,
        _widget: Gtk.Widget,
        _context: Gdk.DragContext,
        _x: int,
        _y: int,
        selection: Gtk.SelectionData,
        _info: int,
        _time: int,
    ) -> None:
        text = selection.get_text()
        if not text:
            uris = selection.get_uris() or []
            text = "\n".join(uris)
        if text:
            self.entry.set_text(text.strip())
            self._analyze(self.entry)

    def _analyze(self, _widget: Gtk.Widget) -> None:
        try:
            sources = extract_youtube_urls(self.entry.get_text())
        except URLValidationError as exc:
            self.window.show_error("Enlace no válido", str(exc))
            return
        self.analyze_button.set_sensitive(False)
        self.analysis_status.set_text(
            "Analizando enlace..." if len(sources) == 1 else f"Analizando {len(sources)} enlaces..."
        )
        self.entry.set_text("")
        remaining = {source.url for source in sources}

        def finished(source_url: str) -> None:
            remaining.discard(source_url)
            if not remaining:
                self.analyze_button.set_sensitive(True)
                self.analysis_status.set_text("")

        for source in sources:
            self.application.analyze_async(
                source,
                lambda result, url=source.url: self._analysis_done(result, url, finished),
                lambda error, url=source.url: self._analysis_failed(error, url, finished),
            )

    def _analysis_done(
        self,
        result: MediaInfo | PlaylistInfo,
        source_url: str,
        finished: Callable[[str], None],
    ) -> None:
        card = AnalysisCard(self.window, result, self._remove_card)
        self.analysis_list.add(card)
        self.analysis_list.show_all()
        finished(source_url)

    def _analysis_failed(
        self,
        error: Exception,
        source_url: str,
        finished: Callable[[str], None],
    ) -> None:
        message = getattr(getattr(error, "friendly", None), "message", str(error))
        technical = getattr(getattr(error, "friendly", None), "technical", "")
        self.window.show_error("No se pudo analizar el enlace", message, technical)
        finished(source_url)

    def _remove_card(self, card: AnalysisCard) -> None:
        self.analysis_list.remove(card)
        self.jobs.reload()
        self.refresh_space()

    def refresh_space(self) -> None:
        output = Path(self.application.settings.get("output_dir"))
        free = disk_free(output)
        self.space_label.set_text(f"{format_bytes(free)} libres" if free is not None else "")


class HistoryPage(Gtk.Box):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.window = window
        add_class(self, "tubo-page")
        heading = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        heading.pack_start(text_label("Historial local", "tubo-title"), True, True, 0)
        clear = Gtk.Button(label="Limpiar historial")
        clear.connect("clicked", self._clear)
        heading.pack_end(clear, False, False, 0)
        self.pack_start(heading, False, False, 0)
        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text("Buscar por título")
        self.search.connect("search-changed", self._search)
        self.pack_start(self.search, False, False, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        self.jobs = JobsList(window, history=True)
        scroll.add(self.jobs)
        self.pack_start(scroll, True, True, 0)

    def _search(self, entry: Gtk.SearchEntry) -> None:
        self.jobs.query = entry.get_text().strip()
        self.jobs.reload()

    def _clear(self, _button: Gtk.Button) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text="Limpiar el historial local",
        )
        dialog.format_secondary_text("Los vídeos descargados no se eliminarán.")
        dialog.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Limpiar", Gtk.ResponseType.OK)
        response = dialog.run()
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            self.window.application.repository.clear_finished()
            self.jobs.reload()


class SettingsDialog(Gtk.Dialog):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__(title="Ajustes", transient_for=window, modal=True)
        self.window = window
        self.application = window.application
        self.set_default_size(620, 430)
        self.add_button("Cerrar", Gtk.ResponseType.CLOSE)
        area = self.get_content_area()
        area.set_border_width(18)
        area.set_spacing(16)

        grid = Gtk.Grid(column_spacing=14, row_spacing=12)
        area.pack_start(grid, False, False, 0)
        grid.attach(text_label("Carpeta predeterminada", "tubo-section-title"), 0, 0, 1, 1)
        self.destination = DestinationButton(
            window, Path(self.application.settings.get("output_dir"))
        )
        grid.attach(self.destination, 1, 0, 1, 1)

        grid.attach(text_label("Comprobar actualizaciones", "tubo-section-title"), 0, 1, 1, 1)
        self.update_switch = Gtk.Switch()
        self.update_switch.set_active(bool(self.application.settings.get("check_updates")))
        self.update_switch.set_halign(Gtk.Align.START)
        grid.attach(self.update_switch, 1, 1, 1, 1)

        grid.attach(text_label("Motor yt-dlp", "tubo-section-title"), 0, 2, 1, 1)
        engine_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.version_label = text_label(self.application.engine.version() or "No instalado")
        check_button = Gtk.Button(label="Buscar actualización")
        check_button.connect("clicked", self._check_update)
        engine_box.pack_start(self.version_label, True, True, 0)
        engine_box.pack_start(check_button, False, False, 0)
        grid.attach(engine_box, 1, 2, 1, 1)

        grid.attach(text_label("Cache de miniaturas", "tubo-section-title"), 0, 3, 1, 1)
        cache_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.cache_label = text_label(format_bytes(self.application.thumbnail_cache.size()))
        clear_cache = Gtk.Button(label="Vaciar caché")
        clear_cache.connect("clicked", self._clear_cache)
        cache_box.pack_start(self.cache_label, True, True, 0)
        cache_box.pack_start(clear_cache, False, False, 0)
        grid.attach(cache_box, 1, 3, 1, 1)

        separator = Gtk.Separator()
        area.pack_start(separator, False, False, 0)
        about = text_label(
            "Tubo Local 1.0.0 no está afiliado a YouTube. No usa cuentas, cookies ni telemetría. "
            "Descarga solamente contenido que tengas derecho a guardar.",
            "tubo-muted",
            wrap=True,
        )
        area.pack_start(about, False, False, 0)
        links = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        links.pack_start(
            Gtk.LinkButton.new_with_label(
                "https://github.com/yt-dlp/yt-dlp", "Motor de descarga"
            ),
            False,
            False,
            0,
        )
        links.pack_start(
            Gtk.LinkButton.new_with_label(
                "https://fr.youtube.com/t/terms", "Condiciones de YouTube"
            ),
            False,
            False,
            0,
        )
        area.pack_start(links, False, False, 0)
        self.connect("response", self._save)
        self.show_all()

    def _save(self, _dialog: Gtk.Dialog, _response: int) -> None:
        self.application.settings.update(
            output_dir=str(self.destination.path),
            check_updates=self.update_switch.get_active(),
        )
        self.window.downloads_page.refresh_space()
        self.destroy()

    def _check_update(self, _button: Gtk.Button) -> None:
        self.application.check_for_updates(manual=True, parent=self)

    def _clear_cache(self, _button: Gtk.Button) -> None:
        self.application.thumbnail_cache.clear()
        self.cache_label.set_text("0 B")


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, application: Any) -> None:
        super().__init__(application=application)
        self.application = application
        self.set_title("Tubo Local")
        self.set_default_size(980, 720)
        self.set_size_request(760, 560)
        self.connect("delete-event", self._delete)
        add_class(self, "tubo-root")

        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        header.set_title("Tubo Local")
        header.set_subtitle("Descargas locales en tu equipo")
        self.set_titlebar(header)

        settings_button = icon_button("preferences-system-symbolic", "Ajustes")
        settings_button.connect("clicked", self._settings)
        header.pack_end(settings_button)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)
        switcher = Gtk.StackSwitcher()
        switcher.set_stack(self.stack)
        header.set_custom_title(switcher)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(root)
        root.pack_start(self.stack, True, True, 0)

        self.downloads_page = DownloadsPage(self)
        self.history_page = HistoryPage(self)
        self.stack.add_titled(self.downloads_page, "downloads", "Descargas")
        self.stack.add_titled(self.history_page, "history", "Historial")

        self.notice_revealer = Gtk.Revealer()
        self.notice_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        notice_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        notice_box.set_border_width(9)
        self.notice_label = text_label()
        self.notice_label.set_hexpand(True)
        close_notice = icon_button("window-close-symbolic", "Ocultar")
        close_notice.connect(
            "clicked", lambda _button: self.notice_revealer.set_reveal_child(False)
        )
        notice_box.pack_start(self.notice_label, True, True, 0)
        notice_box.pack_end(close_notice, False, False, 0)
        self.notice_revealer.add(notice_box)
        root.pack_end(self.notice_revealer, False, False, 0)
        self.refresh_jobs()
        self.show_all()
        self.notice_revealer.set_reveal_child(False)

    def _settings(self, _button: Gtk.Button) -> None:
        SettingsDialog(self)

    def _delete(self, _window: Gtk.Window, _event: Gdk.Event) -> bool:
        return self.application.request_close(self)

    def ingest_text(self, text: str, analyze: bool = False) -> None:
        self.stack.set_visible_child_name("downloads")
        self.downloads_page.entry.set_text(text)
        self.downloads_page.entry.grab_focus()
        if analyze:
            self.downloads_page._analyze(self.downloads_page.entry)

    def refresh_jobs(self) -> None:
        self.downloads_page.jobs.reload()
        self.history_page.jobs.reload()
        self.downloads_page.refresh_space()

    def show_update(self, info: UpdateInfo) -> None:
        self.downloads_page.update_banner.show_update(info)

    def show_notice(self, message: str, error: bool = False) -> None:
        self.notice_label.set_text(message)
        context = self.notice_label.get_style_context()
        if error:
            context.add_class("tubo-error")
        else:
            context.remove_class("tubo-error")
        self.notice_revealer.set_reveal_child(True)
        GLib.timeout_add_seconds(6, self._hide_notice)

    def _hide_notice(self) -> bool:
        self.notice_revealer.set_reveal_child(False)
        return GLib.SOURCE_REMOVE

    def show_error(self, title: str, message: str, technical: str = "") -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.CLOSE,
            text=title,
        )
        dialog.format_secondary_text(message)
        if technical:
            expander = Gtk.Expander(label="Detalles técnicos")
            details = Gtk.Label(label=technical[-5000:], xalign=0)
            details.set_selectable(True)
            details.set_line_wrap(True)
            details.set_max_width_chars(90)
            expander.add(details)
            dialog.get_message_area().pack_start(expander, False, False, 8)
            expander.show_all()
        dialog.run()
        dialog.destroy()
