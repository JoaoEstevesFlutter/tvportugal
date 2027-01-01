"""Main application window for TV Portugal."""

import logging
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from . import APP_ID, APP_NAME, DEFAULT_PLAYLIST_URL, DEFAULT_USER_AGENT
from .config import AppConfig, load_playlist_cache, save_playlist_cache
from .i18n import _
from .m3u_parser import Channel, extract_groups, parse_m3u
from .player import ExternalMpvPlayer, GstPlayer, is_mpv_available

log = logging.getLogger("tv_portugal.window")

ALL_GROUPS_ID = "__all__"
FAVORITES_GROUP_ID = "__favorites__"

CUSTOM_CSS = b"""
.player-viewport {
    background-color: #111315;
    color: #e8ecef;
}
.player-controls {
    padding: 6px 10px;
}
.sidebar-status {
    padding: 6px 10px;
    font-size: 0.9em;
    opacity: 0.85;
}
.player-status-title {
    font-weight: bold;
    font-size: 1.15em;
}
.player-status-subtitle {
    opacity: 0.78;
}
.live-badge {
    background-color: #c01c28;
    color: #ffffff;
    border-radius: 4px;
    padding: 1px 6px;
    font-size: 0.75em;
    font-weight: bold;
}
"""


class TvPortugalWindow(Gtk.ApplicationWindow):
    def __init__(self, application: Gtk.Application, config: AppConfig) -> None:
        super().__init__(application=application, title=APP_NAME)
        self.config = config
        self.set_default_size(config.window_width, config.window_height)
        local_icons = Path(__file__).resolve().parent.parent / "data" / "icons"
        if local_icons.is_dir():
            Gtk.IconTheme.get_default().append_search_path(str(local_icons))
        self.set_icon_name(APP_ID)

        self._channels: List[Channel] = []
        self._channel_by_key: Dict[str, Channel] = {}
        self._current_channel: Optional[Channel] = None
        self._is_fullscreen = False
        self._is_playing = False
        self._is_loading_playlist = False
        self._active_group = ALL_GROUPS_ID

        self._apply_css()

        # Initialize playback backend.
        self._gst_player: Optional[GstPlayer] = None
        self._gst_error = ""
        try:
            self._gst_player = GstPlayer(
                on_state_changed=self._on_player_state_changed,
                on_buffering=self._on_player_buffering,
                on_error=self._on_player_error,
                on_video_available=self._on_video_available,
            )
            self._gst_player.set_volume(config.volume)
            self._gst_player.set_muted(config.muted)
        except Exception as exc:
            self._gst_error = str(exc)

        self._mpv_player = ExternalMpvPlayer(
            on_state_changed=self._on_player_state_changed,
            on_error=self._on_player_error,
        )
        self._mpv_available = is_mpv_available()
        if self._mpv_available and not AppConfig.config_path().is_file():
            config.player_backend = "mpv"
        elif config.player_backend == "mpv" and not self._mpv_available:
            config.player_backend = "gstreamer"

        self._build_headerbar()
        self._build_layout()
        self._setup_window_actions()

        self.connect("key-press-event", self._on_key_press)
        self.connect("window-state-event", self._on_window_state_event)
        self.connect("delete-event", self._on_delete_event)

        # Load cached playlist immediately for instant startup, then refresh.
        cached = load_playlist_cache()
        if cached:
            self._apply_playlist(cached, from_cache=True)

        GLib.idle_add(self.refresh_playlist)

    def _apply_css(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(CUSTOM_CSS)
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    def _build_headerbar(self) -> None:
        self.headerbar = Gtk.HeaderBar()
        self.headerbar.set_show_close_button(True)
        self.headerbar.set_title(APP_NAME)
        self.headerbar.set_subtitle(_("Portuguese Live TV"))
        self.set_titlebar(self.headerbar)

        self.btn_refresh = Gtk.Button.new_from_icon_name(
            "view-refresh-symbolic", Gtk.IconSize.BUTTON
        )
        self.btn_refresh.set_tooltip_text(_("Refresh channel list (Ctrl+R)"))
        self.btn_refresh.connect("clicked", lambda _w: self.refresh_playlist())
        self.headerbar.pack_start(self.btn_refresh)

        menu_model = Gio.Menu()
        menu_model.append(_("Playlist Source…"), "win.playlist-source")
        menu_model.append(_("Language…"), "win.language")
        if self._mpv_available:
            menu_model.append(_("Use External mpv Player"), "win.toggle-mpv")
        section_help = Gio.Menu()
        section_help.append(_("Keyboard Shortcuts"), "win.shortcuts")
        section_help.append(_("About TV Portugal"), "app.about")
        menu_model.append_section(None, section_help)

        menu_btn = Gtk.MenuButton()
        menu_btn.set_image(
            Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON)
        )
        menu_btn.set_menu_model(menu_model)
        menu_btn.set_tooltip_text(_("Main menu"))
        self.headerbar.pack_end(menu_btn)

        self.btn_fullscreen = Gtk.Button.new_from_icon_name(
            "view-fullscreen-symbolic", Gtk.IconSize.BUTTON
        )
        self.btn_fullscreen.set_tooltip_text(_("Toggle fullscreen (F11)"))
        self.btn_fullscreen.connect("clicked", lambda _w: self.toggle_fullscreen())
        self.headerbar.pack_end(self.btn_fullscreen)

    def _build_layout(self) -> None:
        self.paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.paned.set_position(self.config.paned_position)
        self.add(self.paned)

        # --- Left Sidebar ---
        self.sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.sidebar.set_size_request(250, -1)
        self.sidebar.set_margin_top(8)
        self.sidebar.set_margin_bottom(4)
        self.sidebar.set_margin_start(8)
        self.sidebar.set_margin_end(6)
        self.paned.pack1(self.sidebar, resize=False, shrink=False)

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text(_("Search channels…"))
        self.search_entry.connect("search-changed", lambda _w: self.filter.refilter())
        self.sidebar.pack_start(self.search_entry, False, False, 0)

        self.group_store = Gtk.ListStore(str, str)  # id, display label
        self.group_combo = Gtk.ComboBox(model=self.group_store)
        group_renderer = Gtk.CellRendererText()
        self.group_combo.pack_start(group_renderer, True)
        self.group_combo.add_attribute(group_renderer, "text", 1)
        self.group_combo.connect("changed", self._on_group_changed)
        self.sidebar.pack_start(self.group_combo, False, False, 0)
        self._populate_groups([])

        # Channel model: [index, star, name, group, lower_name, key]
        self.channel_store = Gtk.ListStore(int, str, str, str, str, str)
        self.filter = self.channel_store.filter_new()
        self.filter.set_visible_func(self._filter_visible_func)

        self.treeview = Gtk.TreeView(model=self.filter)
        self.treeview.set_headers_visible(False)
        self.treeview.set_activate_on_single_click(False)
        self.treeview.set_tooltip_column(3)
        self.treeview.connect("row-activated", self._on_row_activated)
        self.treeview.get_selection().connect("changed", self._on_selection_changed)

        star_renderer = Gtk.CellRendererText()
        star_col = Gtk.TreeViewColumn("", star_renderer, text=1)
        star_col.set_min_width(24)
        self.treeview.append_column(star_col)

        name_renderer = Gtk.CellRendererText()
        name_renderer.set_property("ellipsize", 3)  # Pango.EllipsizeMode.END
        name_col = Gtk.TreeViewColumn(_("Channel"), name_renderer, text=2)
        name_col.set_expand(True)
        self.treeview.append_column(name_col)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_shadow_type(Gtk.ShadowType.IN)
        scroll.add(self.treeview)
        self.sidebar.pack_start(scroll, True, True, 0)

        status_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        status_row.get_style_context().add_class("sidebar-status")
        self.spinner = Gtk.Spinner()
        status_row.pack_start(self.spinner, False, False, 0)
        self.sidebar_status = Gtk.Label(label=_("Starting…"))
        self.sidebar_status.set_halign(Gtk.Align.START)
        self.sidebar_status.set_ellipsize(3)
        status_row.pack_start(self.sidebar_status, True, True, 0)
        self.sidebar.pack_start(status_row, False, False, 0)

        # --- Right Player Panel ---
        player_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.paned.pack2(player_box, resize=True, shrink=False)

        self.video_eventbox = Gtk.EventBox()
        self.video_eventbox.get_style_context().add_class("player-viewport")
        self.video_eventbox.connect("button-press-event", self._on_video_button_press)
        player_box.pack_start(self.video_eventbox, True, True, 0)

        self.player_stack = Gtk.Stack()
        self.player_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.video_eventbox.add(self.player_stack)

        # Placeholder view
        placeholder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        placeholder.set_valign(Gtk.Align.CENTER)
        placeholder.set_halign(Gtk.Align.CENTER)
        placeholder_icon = Gtk.Image.new_from_icon_name(
            "video-display-symbolic", Gtk.IconSize.DIALOG
        )
        placeholder_icon.set_pixel_size(72)
        placeholder_icon.set_opacity(0.6)
        placeholder.pack_start(placeholder_icon, False, False, 0)

        placeholder_title = Gtk.Label(label=_("Select a channel to start watching"))
        placeholder_title.get_style_context().add_class("player-status-title")
        placeholder.pack_start(placeholder_title, False, False, 0)

        placeholder_hint = Gtk.Label(
            label=_("Double-click a channel or press Enter to play.")
        )
        placeholder_hint.get_style_context().add_class("player-status-subtitle")
        placeholder.pack_start(placeholder_hint, False, False, 0)
        self.player_stack.add_named(placeholder, "placeholder")

        # Video view (GStreamer)
        if self._gst_player and self._gst_player.widget is not None:
            self.player_stack.add_named(self._gst_player.widget, "video")

        # Embedded mpv view (X11 --wid)
        self.mpv_area = Gtk.DrawingArea()
        self.mpv_area.set_app_paintable(True)
        self.player_stack.add_named(self.mpv_area, "mpv")

        # Loading view
        loading_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        loading_box.set_valign(Gtk.Align.CENTER)
        loading_box.set_halign(Gtk.Align.CENTER)
        self.loading_spinner = Gtk.Spinner()
        self.loading_spinner.set_size_request(48, 48)
        loading_box.pack_start(self.loading_spinner, False, False, 0)
        self.loading_title = Gtk.Label(label="")
        self.loading_title.get_style_context().add_class("player-status-title")
        loading_box.pack_start(self.loading_title, False, False, 0)
        self.loading_subtitle = Gtk.Label(label=_("Connecting to stream…"))
        self.loading_subtitle.get_style_context().add_class("player-status-subtitle")
        loading_box.pack_start(self.loading_subtitle, False, False, 0)
        self.player_stack.add_named(loading_box, "loading")

        # Audio / Radio view
        audio_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        audio_box.set_valign(Gtk.Align.CENTER)
        audio_box.set_halign(Gtk.Align.CENTER)
        audio_icon = Gtk.Image.new_from_icon_name(
            "audio-speakers-symbolic", Gtk.IconSize.DIALOG
        )
        audio_icon.set_pixel_size(72)
        audio_box.pack_start(audio_icon, False, False, 0)
        self.audio_title = Gtk.Label(label="")
        self.audio_title.get_style_context().add_class("player-status-title")
        audio_box.pack_start(self.audio_title, False, False, 0)
        self.audio_subtitle = Gtk.Label(label=_("Live broadcast active"))
        self.audio_subtitle.get_style_context().add_class("player-status-subtitle")
        audio_box.pack_start(self.audio_subtitle, False, False, 0)
        self.player_stack.add_named(audio_box, "audio")

        # Error view
        error_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        error_box.set_valign(Gtk.Align.CENTER)
        error_box.set_halign(Gtk.Align.CENTER)
        error_box.set_margin_start(32)
        error_box.set_margin_end(32)
        error_icon = Gtk.Image.new_from_icon_name(
            "dialog-warning-symbolic", Gtk.IconSize.DIALOG
        )
        error_icon.set_pixel_size(64)
        error_box.pack_start(error_icon, False, False, 0)
        self.error_label = Gtk.Label(label="")
        self.error_label.set_line_wrap(True)
        self.error_label.set_justify(Gtk.Justification.CENTER)
        self.error_label.set_max_width_chars(50)
        error_box.pack_start(self.error_label, False, False, 0)
        btn_retry = Gtk.Button(label=_("Retry"))
        btn_retry.connect("clicked", lambda _w: self._reload_current())
        error_box.pack_start(btn_retry, False, False, 0)
        self.player_stack.add_named(error_box, "error")

        self.player_stack.set_visible_child_name("placeholder")

        # Controls Bar
        self.controls_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.controls_bar.get_style_context().add_class("player-controls")
        player_box.pack_start(self.controls_bar, False, False, 0)

        self.btn_play_pause = Gtk.Button.new_from_icon_name(
            "media-playback-start-symbolic", Gtk.IconSize.BUTTON
        )
        self.btn_play_pause.set_tooltip_text(_("Play / Pause (Space)"))
        self.btn_play_pause.set_sensitive(False)
        self.btn_play_pause.connect("clicked", lambda _w: self._toggle_play_pause())
        self.controls_bar.pack_start(self.btn_play_pause, False, False, 0)

        self.btn_stop = Gtk.Button.new_from_icon_name(
            "media-playback-stop-symbolic", Gtk.IconSize.BUTTON
        )
        self.btn_stop.set_tooltip_text(_("Stop"))
        self.btn_stop.set_sensitive(False)
        self.btn_stop.connect("clicked", lambda _w: self._stop_playback())
        self.controls_bar.pack_start(self.btn_stop, False, False, 0)

        self.btn_reload = Gtk.Button.new_from_icon_name(
            "view-refresh-symbolic", Gtk.IconSize.BUTTON
        )
        self.btn_reload.set_tooltip_text(_("Reconnect stream"))
        self.btn_reload.set_sensitive(False)
        self.btn_reload.connect("clicked", lambda _w: self._reload_current())
        self.controls_bar.pack_start(self.btn_reload, False, False, 0)

        self.btn_favorite = Gtk.Button.new_from_icon_name(
            "non-starred-symbolic", Gtk.IconSize.BUTTON
        )
        self.btn_favorite.set_tooltip_text(_("Toggle favorite"))
        self.btn_favorite.set_sensitive(False)
        self.btn_favorite.connect("clicked", lambda _w: self._toggle_current_favorite())
        self.controls_bar.pack_start(self.btn_favorite, False, False, 0)

        self.live_badge = Gtk.Label(label=_("LIVE"))
        self.live_badge.get_style_context().add_class("live-badge")
        self.live_badge.set_no_show_all(True)
        self.controls_bar.pack_start(self.live_badge, False, False, 4)

        self.player_status_label = Gtk.Label(label="")
        self.player_status_label.set_halign(Gtk.Align.START)
        self.player_status_label.set_ellipsize(3)
        self.controls_bar.pack_start(self.player_status_label, True, True, 4)

        self.btn_mute = Gtk.Button.new_from_icon_name(
            "audio-volume-muted-symbolic"
            if self.config.muted
            else "audio-volume-high-symbolic",
            Gtk.IconSize.BUTTON,
        )
        self.btn_mute.set_tooltip_text(_("Mute / Unmute (M)"))
        self.btn_mute.connect("clicked", lambda _w: self._toggle_mute())
        self.controls_bar.pack_end(self.btn_mute, False, False, 0)

        self.volume_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0, 100, 5
        )
        self.volume_scale.set_draw_value(False)
        self.volume_scale.set_size_request(96, -1)
        self.volume_scale.set_value(self.config.volume * 100.0)
        self.volume_scale.set_tooltip_text(_("Volume"))
        self.volume_scale.connect("value-changed", self._on_volume_changed)
        self.controls_bar.pack_end(self.volume_scale, False, False, 0)

    def _setup_window_actions(self) -> None:
        action_source = Gio.SimpleAction.new("playlist-source", None)
        action_source.connect("activate", self._on_playlist_source_dialog)
        self.add_action(action_source)

        action_language = Gio.SimpleAction.new("language", None)
        action_language.connect("activate", self._on_language_dialog)
        self.add_action(action_language)

        action_shortcuts = Gio.SimpleAction.new("shortcuts", None)
        action_shortcuts.connect("activate", self._on_shortcuts_dialog)
        self.add_action(action_shortcuts)

        if self._mpv_available:
            state = GLib.Variant.new_boolean(self.config.player_backend == "mpv")
            action_mpv = Gio.SimpleAction.new_stateful("toggle-mpv", None, state)
            action_mpv.connect("change-state", self._on_toggle_mpv)
            self.add_action(action_mpv)

    def _populate_groups(self, groups: List[str]) -> None:
        current = self._active_group
        self.group_store.clear()
        self.group_store.append([ALL_GROUPS_ID, _("All Categories")])
        self.group_store.append([FAVORITES_GROUP_ID, _("Favorites")])
        for grp in groups:
            self.group_store.append([grp, grp])

        restore_idx = 0
        for idx, row in enumerate(self.group_store):
            if row[0] == current:
                restore_idx = idx
                break
        self.group_combo.set_active(restore_idx)

    def _on_group_changed(self, combo: Gtk.ComboBox) -> None:
        tree_iter = combo.get_active_iter()
        if tree_iter is not None:
            self._active_group = self.group_store[tree_iter][0]
            if hasattr(self, "filter"):
                self.filter.refilter()

    def _filter_visible_func(self, model, tree_iter, _data) -> bool:
        group = model[tree_iter][3]
        lower_name = model[tree_iter][4]
        key = model[tree_iter][5]

        if self._active_group == FAVORITES_GROUP_ID:
            if not self.config.is_favorite(key):
                return False
        elif self._active_group != ALL_GROUPS_ID and group != self._active_group:
            return False

        query = self.search_entry.get_text().strip().lower()
        if query and query not in lower_name and query not in group.lower():
            return False
        return True

    def refresh_playlist(self) -> bool:
        if self._is_loading_playlist:
            return GLib.SOURCE_REMOVE
        self._is_loading_playlist = True
        self.btn_refresh.set_sensitive(False)
        self.spinner.start()
        self.sidebar_status.set_text(_("Loading channels…"))

        url = self.config.playlist_url
        thread = threading.Thread(
            target=self._download_playlist, args=(url,), daemon=True
        )
        thread.start()
        return GLib.SOURCE_REMOVE

    def _download_playlist(self, url: str) -> None:
        log.debug("Downloading playlist from %s", url)
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": DEFAULT_USER_AGENT}
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                content = resp.read().decode("utf-8", errors="ignore")
            log.debug("Downloaded playlist (%d bytes)", len(content))
            save_playlist_cache(content)
            GLib.idle_add(self._on_playlist_loaded, content)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            log.error("Playlist download failed: %s", exc)
            GLib.idle_add(self._on_playlist_error, str(exc))

    def _on_playlist_loaded(self, content: str) -> bool:
        self._is_loading_playlist = False
        self.spinner.stop()
        self.btn_refresh.set_sensitive(True)
        self._apply_playlist(content, from_cache=False)
        return GLib.SOURCE_REMOVE

    def _on_playlist_error(self, error_msg: str) -> bool:
        self._is_loading_playlist = False
        self.spinner.stop()
        self.btn_refresh.set_sensitive(True)
        if self._channels:
            self.sidebar_status.set_text(
                _("Offline — showing {count} cached channels").format(
                    count=len(self._channels)
                )
            )
        else:
            self.sidebar_status.set_text(
                _("Failed to load playlist: {error}").format(error=error_msg)
            )
        return GLib.SOURCE_REMOVE

    def _apply_playlist(self, content: str, from_cache: bool) -> None:
        channels = parse_m3u(content, base_url=self.config.playlist_url)
        log.debug("Parsed %d channels (from_cache=%s)", len(channels), from_cache)
        self._channels = channels
        self._channel_by_key = {ch.key: ch for ch in channels}

        self.channel_store.clear()
        for idx, ch in enumerate(channels):
            star = "★" if self.config.is_favorite(ch.key) else ""
            self.channel_store.append(
                [idx, star, ch.name, ch.group, ch.name.lower(), ch.key]
            )

        self._populate_groups(extract_groups(channels))
        self.filter.refilter()

        if from_cache:
            self.sidebar_status.set_text(
                _("{count} cached channels").format(count=len(channels))
            )
        else:
            self.sidebar_status.set_text(
                _("{count} channels loaded").format(count=len(channels))
            )

    def _get_selected_channel(self) -> Optional[Channel]:
        selection = self.treeview.get_selection()
        model, tree_iter = selection.get_selected()
        if tree_iter is None:
            return None
        idx = model[tree_iter][0]
        if 0 <= idx < len(self._channels):
            return self._channels[idx]
        return None

    def _on_selection_changed(self, _selection) -> None:
        ch = self._current_channel or self._get_selected_channel()
        self._update_favorite_button(ch)

    def _update_favorite_button(self, channel: Optional[Channel]) -> None:
        if channel is None:
            self.btn_favorite.set_sensitive(False)
            self.btn_favorite.set_image(
                Gtk.Image.new_from_icon_name(
                    "non-starred-symbolic", Gtk.IconSize.BUTTON
                )
            )
            return
        self.btn_favorite.set_sensitive(True)
        icon = (
            "starred-symbolic"
            if self.config.is_favorite(channel.key)
            else "non-starred-symbolic"
        )
        self.btn_favorite.set_image(
            Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
        )

    def _toggle_current_favorite(self) -> None:
        ch = self._current_channel or self._get_selected_channel()
        if ch is None:
            return
        is_fav = self.config.toggle_favorite(ch.key)
        self.config.save()

        star = "★" if is_fav else ""
        for row in self.channel_store:
            if row[5] == ch.key:
                row[1] = star

        self._update_favorite_button(ch)
        if self._active_group == FAVORITES_GROUP_ID:
            self.filter.refilter()

    def _on_row_activated(self, treeview, path, _column) -> None:
        model = treeview.get_model()
        tree_iter = model.get_iter(path)
        idx = model[tree_iter][0]
        if 0 <= idx < len(self._channels):
            self.play_channel(self._channels[idx])

    def play_channel(self, channel: Channel) -> None:
        self._stop_playback()
        log.debug(
            "play_channel: name=%r group=%r backend=%s url=%s",
            channel.name,
            channel.group,
            self.config.player_backend,
            channel.url,
        )
        self._current_channel = channel
        self.config.last_channel_id = channel.key
        self.headerbar.set_subtitle(channel.name)
        self.btn_play_pause.set_sensitive(True)
        self.btn_stop.set_sensitive(True)
        self.btn_reload.set_sensitive(True)
        self._update_favorite_button(channel)

        if self.config.player_backend == "mpv" and self._mpv_available:
            if self._gst_player:
                self._gst_player.stop()
            # Replace DrawingArea so each channel gets a fresh X11 window ID.
            self.player_stack.remove(self.mpv_area)
            self.mpv_area.destroy()
            self.mpv_area = Gtk.DrawingArea()
            self.mpv_area.set_app_paintable(True)
            self.mpv_area.show()
            self.player_stack.add_named(self.mpv_area, "mpv")
            self.player_stack.set_visible_child_name("mpv")
            self.mpv_area.realize()
            gdk_win = self.mpv_area.get_window()
            wid = gdk_win.get_xid() if gdk_win and hasattr(gdk_win, "get_xid") else None
            self._mpv_player.play_channel(
                channel,
                wid=wid,
                volume=self.config.volume,
                muted=self.config.muted,
            )
            if wid is None:
                self.audio_title.set_text(channel.name)
                self.audio_subtitle.set_text(_("Playing in external mpv window"))
                self.player_stack.set_visible_child_name("audio")
            self.player_status_label.set_text(channel.name)
            self.live_badge.show()
            return

        if self._gst_player is None:
            self.error_label.set_text(
                self._gst_error or _("No media backend is available.")
            )
            self.player_stack.set_visible_child_name("error")
            return

        self.player_status_label.set_text(_("Connecting…"))
        self.loading_title.set_text(channel.name)
        self.loading_subtitle.set_text(_("Connecting to stream…"))
        self.loading_spinner.start()
        self.player_stack.set_visible_child_name("loading")
        self._gst_player.play_channel(channel)

    def _on_player_state_changed(self, state: str) -> None:
        def update() -> bool:
            if state == "playing":
                self._is_playing = True
                self.loading_spinner.stop()
                self.btn_play_pause.set_image(
                    Gtk.Image.new_from_icon_name(
                        "media-playback-pause-symbolic", Gtk.IconSize.BUTTON
                    )
                )
                self.live_badge.show()
                if self._current_channel:
                    self.player_status_label.set_text(self._current_channel.name)
            elif state == "paused":
                self._is_playing = False
                self.btn_play_pause.set_image(
                    Gtk.Image.new_from_icon_name(
                        "media-playback-start-symbolic", Gtk.IconSize.BUTTON
                    )
                )
                self.player_status_label.set_text(_("Paused"))
            elif state == "loading":
                self.loading_spinner.start()
                self.player_stack.set_visible_child_name("loading")
                self.player_status_label.set_text(_("Loading stream…"))
            elif state == "reconnecting":
                self.live_badge.hide()
                self.loading_spinner.start()
                self.loading_subtitle.set_text(_("Reconnecting…"))
                self.player_stack.set_visible_child_name("loading")
                self.player_status_label.set_text(_("Reconnecting…"))
            elif state == "stopped":
                self._is_playing = False
                self.live_badge.hide()
                self.btn_play_pause.set_image(
                    Gtk.Image.new_from_icon_name(
                        "media-playback-start-symbolic", Gtk.IconSize.BUTTON
                    )
                )
                self.player_status_label.set_text(_("Stopped"))
            elif state == "error":
                self._is_playing = False
                self.live_badge.hide()
                self.player_status_label.set_text(_("Playback error"))
            return GLib.SOURCE_REMOVE

        GLib.idle_add(update)

    def _on_player_buffering(self, percent: int) -> None:
        def update() -> bool:
            if 0 < percent < 100:
                self.player_status_label.set_text(
                    _("Buffering {percent}%…").format(percent=percent)
                )
            elif percent >= 100 and self._current_channel:
                self.player_status_label.set_text(self._current_channel.name)
            return GLib.SOURCE_REMOVE

        GLib.idle_add(update)

    def _on_player_error(self, message: str) -> None:
        def update() -> bool:
            self.error_label.set_text(message)
            self.player_stack.set_visible_child_name("error")
            return GLib.SOURCE_REMOVE

        GLib.idle_add(update)

    def _on_video_available(self, has_video: bool) -> None:
        def update() -> bool:
            if self._current_channel is None:
                self.player_stack.set_visible_child_name("placeholder")
            elif has_video and self._gst_player and self._gst_player.widget is not None:
                self.player_stack.set_visible_child_name("video")
            elif self._is_playing:
                self.audio_title.set_text(self._current_channel.name)
                self.audio_subtitle.set_text(_("Audio stream playing"))
                self.player_stack.set_visible_child_name("audio")
            return GLib.SOURCE_REMOVE

        GLib.idle_add(update)

    def _toggle_play_pause(self) -> None:
        if self.config.player_backend == "mpv":
            return
        if self._gst_player:
            self._gst_player.toggle_pause()

    def _reload_current(self) -> None:
        if self._current_channel is not None:
            self.play_channel(self._current_channel)

    def _stop_playback(self) -> None:
        self.loading_spinner.stop()
        self._mpv_player.stop()
        if self._gst_player:
            self._gst_player.stop()
        self.headerbar.set_subtitle(_("Portuguese Live TV"))
        self.player_stack.set_visible_child_name("placeholder")
        self.live_badge.hide()

    def _on_volume_changed(self, scale: Gtk.Scale) -> None:
        vol = scale.get_value() / 100.0
        self.config.volume = vol
        if self._gst_player:
            self._gst_player.set_volume(vol)
        self._update_volume_icon()

    def _toggle_mute(self) -> None:
        self.config.muted = not self.config.muted
        if self._gst_player:
            self._gst_player.set_muted(self.config.muted)
        self._update_volume_icon()

    def _update_volume_icon(self) -> None:
        if self.config.muted or self.config.volume <= 0.01:
            icon = "audio-volume-muted-symbolic"
        elif self.config.volume < 0.35:
            icon = "audio-volume-low-symbolic"
        elif self.config.volume < 0.7:
            icon = "audio-volume-medium-symbolic"
        else:
            icon = "audio-volume-high-symbolic"
        self.btn_mute.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))

    def toggle_fullscreen(self) -> None:
        if self._is_fullscreen:
            self.unfullscreen()
        else:
            self.fullscreen()

    def _on_window_state_event(self, _widget, event) -> bool:
        self._is_fullscreen = bool(
            event.new_window_state & Gdk.WindowState.FULLSCREEN
        )
        if self._is_fullscreen:
            self.sidebar.hide()
            self.controls_bar.hide()
            self.btn_fullscreen.set_image(
                Gtk.Image.new_from_icon_name(
                    "view-restore-symbolic", Gtk.IconSize.BUTTON
                )
            )
        else:
            self.sidebar.show()
            self.controls_bar.show()
            self.btn_fullscreen.set_image(
                Gtk.Image.new_from_icon_name(
                    "view-fullscreen-symbolic", Gtk.IconSize.BUTTON
                )
            )
        return False

    def _on_video_button_press(self, _widget, event) -> bool:
        if event.type == Gdk.EventType._2BUTTON_PRESS and event.button == 1:
            self.toggle_fullscreen()
            return True
        return False

    def _on_key_press(self, _widget, event) -> bool:
        state = event.state & Gtk.accelerator_get_default_mod_mask()
        keyval = event.keyval
        focus = self.get_focus()
        in_entry = isinstance(focus, Gtk.Entry)

        if state == Gdk.ModifierType.CONTROL_MASK and keyval == Gdk.KEY_f:
            self.search_entry.grab_focus()
            return True
        if state == Gdk.ModifierType.CONTROL_MASK and keyval == Gdk.KEY_r:
            self.refresh_playlist()
            return True
        if keyval == Gdk.KEY_F5:
            self.refresh_playlist()
            return True
        if keyval == Gdk.KEY_F11:
            self.toggle_fullscreen()
            return True
        if keyval == Gdk.KEY_Escape and self._is_fullscreen:
            self.unfullscreen()
            return True
        if not in_entry:
            if keyval in (Gdk.KEY_f, Gdk.KEY_F):
                self.toggle_fullscreen()
                return True
            if keyval in (Gdk.KEY_m, Gdk.KEY_M):
                self._toggle_mute()
                return True
            if keyval == Gdk.KEY_space and self._current_channel is not None:
                self._toggle_play_pause()
                return True
        return False

    def _on_toggle_mpv(self, action: Gio.SimpleAction, value: GLib.Variant) -> None:
        use_mpv = value.get_boolean()
        action.set_state(value)
        self.config.player_backend = "mpv" if use_mpv else "gstreamer"
        self.config.save()
        if self._current_channel is not None:
            self.play_channel(self._current_channel)

    def _on_playlist_source_dialog(self, _action, _param) -> None:
        dialog = Gtk.Dialog(
            title=_("Playlist Source"),
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
        )
        dialog.add_button(_("Reset Default"), Gtk.ResponseType.REJECT)
        dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(_("Save"), Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.set_default_size(460, -1)

        box = dialog.get_content_area()
        box.set_spacing(8)
        box.set_border_width(14)

        label = Gtk.Label(
            label=_("Enter an M3U/M3U8 playlist URL (HTTP or HTTPS):")
        )
        label.set_halign(Gtk.Align.START)
        box.pack_start(label, False, False, 0)

        entry = Gtk.Entry()
        entry.set_text(self.config.playlist_url)
        entry.set_activates_default(True)
        box.pack_start(entry, False, False, 0)

        dialog.show_all()
        response = dialog.run()
        new_url = entry.get_text().strip()
        dialog.destroy()

        if response == Gtk.ResponseType.REJECT:
            self.config.playlist_url = DEFAULT_PLAYLIST_URL
            self.config.save()
            self.refresh_playlist()
        elif response == Gtk.ResponseType.OK and new_url.startswith(
            ("http://", "https://")
        ):
            self.config.playlist_url = new_url
            self.config.save()
            self.refresh_playlist()

    def _on_language_dialog(self, _action, _param) -> None:
        dialog = Gtk.Dialog(
            title=_("Language"),
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
        )
        dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(_("Save"), Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.set_default_size(340, -1)

        box = dialog.get_content_area()
        box.set_spacing(8)
        box.set_border_width(14)

        label = Gtk.Label(label=_("Choose application language:"))
        label.set_halign(Gtk.Align.START)
        box.pack_start(label, False, False, 0)

        combo = Gtk.ComboBoxText()
        options = [
            ("system", _("System Default")),
            ("en", "English"),
            ("pt", "Português"),
        ]
        for lang_id, lang_label in options:
            combo.append(lang_id, lang_label)
        combo.set_active_id(self.config.language)
        box.pack_start(combo, False, False, 0)

        hint = Gtk.Label(label=_("Restart the app to apply the new language."))
        hint.set_halign(Gtk.Align.START)
        hint.get_style_context().add_class("player-status-subtitle")
        box.pack_start(hint, False, False, 0)

        dialog.show_all()
        response = dialog.run()
        selected = combo.get_active_id()
        dialog.destroy()

        if response == Gtk.ResponseType.OK and selected in ("system", "en", "pt"):
            self.config.language = selected
            self.config.save()

    def _on_shortcuts_dialog(self, _action, _param) -> None:
        text = _(
            "Ctrl+F — Search channels\n"
            "Ctrl+R / F5 — Refresh playlist\n"
            "Double-click / Enter — Play channel\n"
            "Space — Play / Pause\n"
            "M — Mute / Unmute\n"
            "F / F11 — Toggle fullscreen\n"
            "Esc — Exit fullscreen\n"
            "Ctrl+Q — Quit"
        )
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.CLOSE,
            text=_("Keyboard Shortcuts"),
        )
        dialog.format_secondary_text(text)
        dialog.run()
        dialog.destroy()

    def _on_delete_event(self, _widget, _event) -> bool:
        self.save_and_cleanup()
        return False

    def save_and_cleanup(self) -> None:
        width, height = self.get_size()
        if not self._is_fullscreen:
            self.config.window_width = width
            self.config.window_height = height
            self.config.paned_position = self.paned.get_position()
        self.config.save()
        self._mpv_player.cleanup()
        if self._gst_player:
            self._gst_player.cleanup()
