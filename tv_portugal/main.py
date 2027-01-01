"""GTK Application entry point for TV Portugal."""

import logging
import os
import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk

from . import APP_ID, APP_NAME, APP_VERSION
from .config import AppConfig
from .i18n import _, set_language
from .window import TvPortugalWindow


class TvPortugalApplication(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.FLAGS_NONE,
        )
        GLib.set_application_name(APP_NAME)
        GLib.set_prgname(APP_ID)
        self._window: TvPortugalWindow | None = None

    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)

        about_action = Gio.SimpleAction.new("about", None)
        about_action.connect("activate", self._on_about)
        self.add_action(about_action)

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", self._on_quit)
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Primary>q"])

    def do_activate(self) -> None:
        if self._window is None:
            config = AppConfig.load()
            set_language(config.language)
            self._window = TvPortugalWindow(self, config)
            self._window.show_all()
        self._window.present()

    def _on_about(self, _action, _param) -> None:
        dialog = Gtk.AboutDialog(transient_for=self._window, modal=True)
        dialog.set_program_name(APP_NAME)
        dialog.set_version(APP_VERSION)
        dialog.set_comments(
            _("Simple IPTV player for public free-to-air Portuguese channels.")
        )
        dialog.set_website("https://m3upt.com")
        dialog.set_website_label("M3UPT")
        dialog.set_license_type(Gtk.License.GPL_3_0)
        dialog.set_logo_icon_name(APP_ID)
        dialog.set_authors(["TV Portugal Contributors"])
        dialog.run()
        dialog.destroy()

    def _on_quit(self, _action, _param) -> None:
        if self._window is not None:
            self._window.save_and_cleanup()
        self.quit()


def main() -> int:
    debug = os.environ.get("TV_PORTUGAL_DEBUG", "").lower() in ("1", "true", "yes")
    if "--debug" in sys.argv:
        debug = True
        sys.argv.remove("--debug")
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    app = TvPortugalApplication()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
