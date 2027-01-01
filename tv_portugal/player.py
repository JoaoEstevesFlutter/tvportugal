"""Media playback backends: embedded GStreamer (default) and optional external mpv."""

import logging
import shutil
import subprocess
from typing import Callable, Optional

import gi

gi.require_version("Gst", "1.0")
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gst, Gtk

from . import DEFAULT_USER_AGENT
from .i18n import _
from .m3u_parser import Channel

Gst.init(None)

log = logging.getLogger("tv_portugal.player")

MAX_RECONNECT_ATTEMPTS = 3
RECONNECT_DELAY_SECONDS = 2


def is_mpv_available() -> bool:
    """Return True if an mpv binary is available on PATH."""
    return shutil.which("mpv") is not None


class GstPlayer:
    """Embedded HLS/IPTV player powered by GStreamer playbin + gtksink."""

    def __init__(
        self,
        on_state_changed: Optional[Callable[[str], None]] = None,
        on_buffering: Optional[Callable[[int], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
        on_video_available: Optional[Callable[[bool], None]] = None,
    ) -> None:
        self._on_state_changed = on_state_changed
        self._on_buffering = on_buffering
        self._on_error = on_error
        self._on_video_available = on_video_available

        self._current_channel: Optional[Channel] = None
        self._reconnect_attempts = 0
        self._reconnect_source_id = 0
        self._stopping = False
        self._has_video = False
        self._volume = 0.8
        self._muted = False

        self.playbin = Gst.ElementFactory.make("playbin", "tv-portugal-playbin")
        self.video_sink = Gst.ElementFactory.make("gtksink", "tv-portugal-gtksink")
        self.widget: Optional[Gtk.Widget] = None

        if self.playbin is None:
            raise RuntimeError(_("GStreamer playbin element is not available."))

        if self.video_sink is not None:
            self.video_sink.set_property("force-aspect-ratio", True)
            self.playbin.set_property("video-sink", self.video_sink)
            self.widget = self.video_sink.get_property("widget")

        self.playbin.set_property("buffer-duration", 4 * Gst.SECOND)
        self.playbin.set_property("volume", self._volume)
        self.playbin.set_property("mute", self._muted)
        self.playbin.connect("source-setup", self._on_source_setup)
        self.playbin.connect("deep-element-added", self._on_deep_element_added)

        self._bus = self.playbin.get_bus()
        self._bus.add_signal_watch()
        self._bus.connect("message", self._on_bus_message)

    def _on_deep_element_added(self, _bin, _sub_bin, element) -> None:
        factory = element.get_factory()
        if factory and factory.get_name() == "souphttpsrc":
            self._on_source_setup(self.playbin, element)

    def _on_source_setup(self, _playbin, source) -> None:
        factory = source.get_factory()
        factory_name = factory.get_name() if factory else ""
        if factory_name != "souphttpsrc":
            return

        user_agent = (
            self._current_channel.user_agent
            if self._current_channel and self._current_channel.user_agent
            else DEFAULT_USER_AGENT
        )
        props = {p.name for p in source.list_properties()}
        if "user-agent" in props:
            source.set_property("user-agent", user_agent)
        if "timeout" in props:
            source.set_property("timeout", 15)
        if "retries" in props:
            source.set_property("retries", 3)
        if "keep-alive" in props:
            source.set_property("keep-alive", True)
        if "ssl-strict" in props:
            source.set_property("ssl-strict", True)

        referrer = self._current_channel.referrer if self._current_channel else ""
        if not referrer and self._current_channel and "rtp.pt" in self._current_channel.url:
            referrer = "https://www.rtp.pt/"

        if referrer and "extra-headers" in props:
            headers = Gst.Structure.new_empty("headers")
            headers.set_value("Referer", referrer)
            origin = referrer.rstrip("/")
            if origin.startswith(("http://", "https://")):
                parts = origin.split("/", 3)
                if len(parts) >= 3:
                    headers.set_value("Origin", f"{parts[0]}//{parts[2]}")
            source.set_property("extra-headers", headers)

        log.debug(
            "souphttpsrc configured: uri=%s user-agent=%r referrer=%r",
            self._current_channel.url if self._current_channel else "",
            user_agent,
            referrer,
        )

    def _cancel_reconnect(self) -> None:
        if self._reconnect_source_id:
            GLib.source_remove(self._reconnect_source_id)
            self._reconnect_source_id = 0

    def _schedule_reconnect(self, reason: str) -> bool:
        if self._stopping or self._current_channel is None:
            return False
        if self._reconnect_attempts >= MAX_RECONNECT_ATTEMPTS:
            return False
        self._reconnect_attempts += 1
        delay = RECONNECT_DELAY_SECONDS * self._reconnect_attempts
        if self._on_state_changed:
            self._on_state_changed("reconnecting")
        if self._on_error:
            self._on_error(
                _("Stream interrupted. Reconnecting ({attempt}/{total})…").format(
                    attempt=self._reconnect_attempts,
                    total=MAX_RECONNECT_ATTEMPTS,
                )
            )
        self._cancel_reconnect()
        self._reconnect_source_id = GLib.timeout_add_seconds(
            delay, self._do_reconnect
        )
        return True

    def _do_reconnect(self) -> bool:
        self._reconnect_source_id = 0
        if self._stopping or self._current_channel is None:
            return GLib.SOURCE_REMOVE
        self._start_pipeline(self._current_channel)
        return GLib.SOURCE_REMOVE

    def _start_pipeline(self, channel: Channel) -> None:
        self.playbin.set_state(Gst.State.NULL)
        self._has_video = False
        if self._on_video_available:
            self._on_video_available(False)
        self.playbin.set_property("uri", channel.url)
        self.playbin.set_property("volume", self._volume)
        self.playbin.set_property("mute", self._muted)
        ret = self.playbin.set_state(Gst.State.PLAYING)
        if ret == Gst.StateChangeReturn.FAILURE:
            if self._on_error:
                self._on_error(_("Unable to start playback for this channel."))
            if self._on_state_changed:
                self._on_state_changed("error")
        elif self._on_state_changed:
            self._on_state_changed("loading")

    def play_channel(self, channel: Channel) -> None:
        self._cancel_reconnect()
        self._stopping = False
        self._reconnect_attempts = 0
        self._current_channel = channel
        self._start_pipeline(channel)

    def toggle_pause(self) -> None:
        if self._current_channel is None:
            return
        _ret, state, _pending = self.playbin.get_state(0)
        if state == Gst.State.PLAYING:
            self.playbin.set_state(Gst.State.PAUSED)
        else:
            self.playbin.set_state(Gst.State.PLAYING)

    def reload(self) -> None:
        if self._current_channel is not None:
            self.play_channel(self._current_channel)

    def stop(self) -> None:
        self._stopping = True
        self._cancel_reconnect()
        self._has_video = False
        if self._on_video_available:
            self._on_video_available(False)
        self.playbin.set_state(Gst.State.NULL)
        if self._on_state_changed:
            self._on_state_changed("stopped")

    def set_volume(self, volume: float) -> None:
        self._volume = max(0.0, min(1.0, float(volume)))
        self.playbin.set_property("volume", self._volume)

    def get_volume(self) -> float:
        return self._volume

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        self.playbin.set_property("mute", self._muted)

    def get_muted(self) -> bool:
        return self._muted

    def cleanup(self) -> None:
        self.stop()
        self._bus.remove_signal_watch()

    def _check_video_stream(self) -> None:
        n_video = self.playbin.get_property("n-video")
        has_video = bool(n_video and n_video > 0)
        if has_video != self._has_video:
            self._has_video = has_video
            if self._on_video_available:
                self._on_video_available(has_video)

    def _on_bus_message(self, _bus, message) -> None:
        msg_type = message.type

        if msg_type == Gst.MessageType.ERROR:
            err, debug = message.parse_error()
            error_text = err.message if err else _("Unknown playback error.")
            log.error("GStreamer ERROR: %s | debug=%s", error_text, debug)
            self.playbin.set_state(Gst.State.NULL)
            if not self._schedule_reconnect(error_text):
                if self._on_state_changed:
                    self._on_state_changed("error")
                if self._on_error:
                    self._on_error(
                        _("Could not play stream: {error}").format(error=error_text)
                    )

        elif msg_type == Gst.MessageType.WARNING:
            warn, debug = message.parse_warning()
            log.warning(
                "GStreamer WARNING: %s | debug=%s",
                warn.message if warn else "",
                debug,
            )

        elif msg_type == Gst.MessageType.EOS:
            self.playbin.set_state(Gst.State.NULL)
            if not self._schedule_reconnect("EOS"):
                if self._on_state_changed:
                    self._on_state_changed("stopped")

        elif msg_type == Gst.MessageType.BUFFERING:
            percent = message.parse_buffering()
            if self._on_buffering:
                self._on_buffering(percent)

        elif msg_type == Gst.MessageType.STATE_CHANGED:
            if message.src == self.playbin:
                _old, new, _pending = message.parse_state_changed()
                if new == Gst.State.PLAYING:
                    self._reconnect_attempts = 0
                    self._check_video_stream()
                    if self._on_state_changed:
                        self._on_state_changed("playing")
                elif new == Gst.State.PAUSED:
                    self._check_video_stream()
                    if self._on_state_changed:
                        self._on_state_changed("paused")

        elif msg_type == Gst.MessageType.STREAM_START:
            self._check_video_stream()


class ExternalMpvPlayer:
    """Optional external mpv launcher when installed outside Flatpak."""

    def __init__(
        self,
        on_state_changed: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._on_state_changed = on_state_changed
        self._on_error = on_error
        self._process: Optional[subprocess.Popen] = None
        self._current_channel: Optional[Channel] = None
        self._current_wid: Optional[int] = None
        self._stopping = False
        self._reconnect_attempts = 0
        self._poll_source_id = 0
        self._retry_source_id = 0

    def _cancel_timers(self) -> None:
        if self._poll_source_id:
            GLib.source_remove(self._poll_source_id)
            self._poll_source_id = 0
        if self._retry_source_id:
            GLib.source_remove(self._retry_source_id)
            self._retry_source_id = 0

    def play_channel(
        self,
        channel: Channel,
        wid: Optional[int] = None,
        volume: float = 0.8,
        muted: bool = False,
    ) -> None:
        self._cancel_timers()
        self._stopping = False
        self._reconnect_attempts = 0
        self._current_channel = channel
        self._current_wid = wid
        self._volume = max(0, min(100, int(round(volume * 100))))
        self._muted = muted
        self._launch(channel, wid)

    def _launch(self, channel: Channel, wid: Optional[int]) -> None:
        self._terminate_process()
        from gi.repository import Gdk
        display = Gdk.Display.get_default()
        if display is not None:
            display.sync()
        user_agent = channel.user_agent or DEFAULT_USER_AGENT
        cmd = [
            "mpv",
            f"--title={channel.name}",
            f"--user-agent={user_agent}",
            "--demuxer-lavf-o=reconnect=1,reconnect_streamed=1,reconnect_delay_max=5",
            "--stream-lavf-o=reconnect=1,reconnect_streamed=1,reconnect_delay_max=5",
            "--cache=yes",
            "--cache-secs=10",
            "--demuxer-max-bytes=50M",
            f"--volume={getattr(self, '_volume', 80)}",
            f"--mute={'yes' if getattr(self, '_muted', False) else 'no'}",
        ]
        if wid is not None:
            cmd.extend([f"--wid={wid}", "--vo=xv,x11,gpu"])
        if channel.referrer:
            cmd.append(f"--referrer={channel.referrer}")
        cmd.append(channel.url)
        log.debug("Launching mpv: %s", " ".join(cmd))
        self._process = subprocess.Popen(cmd)
        if self._on_state_changed:
            self._on_state_changed("playing")
        self._poll_source_id = GLib.timeout_add(500, self._poll_process)

    def _poll_process(self) -> bool:
        if self._stopping or self._process is None:
            self._poll_source_id = 0
            return GLib.SOURCE_REMOVE
        ret = self._process.poll()
        if ret is None:
            return GLib.SOURCE_CONTINUE

        self._poll_source_id = 0
        if ret == 0:
            if self._on_state_changed:
                self._on_state_changed("stopped")
            return GLib.SOURCE_REMOVE

        log.warning("mpv exited with code %s", ret)
        if (
            self._current_channel is not None
            and self._reconnect_attempts < MAX_RECONNECT_ATTEMPTS
        ):
            self._reconnect_attempts += 1
            delay = RECONNECT_DELAY_SECONDS * self._reconnect_attempts
            if self._on_state_changed:
                self._on_state_changed("reconnecting")
            self._retry_source_id = GLib.timeout_add_seconds(
                delay, self._do_retry
            )
        else:
            if self._on_state_changed:
                self._on_state_changed("error")
            if self._on_error:
                self._on_error(
                    _("Stream failed after {attempts} attempts (exit code {code}).").format(
                        attempts=MAX_RECONNECT_ATTEMPTS,
                        code=ret,
                    )
                )
        return GLib.SOURCE_REMOVE

    def _do_retry(self) -> bool:
        self._retry_source_id = 0
        if self._stopping or self._current_channel is None:
            return GLib.SOURCE_REMOVE
        self._launch(self._current_channel, self._current_wid)
        return GLib.SOURCE_REMOVE

    def _terminate_process(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self._process = None

    def stop(self) -> None:
        self._stopping = True
        self._cancel_timers()
        self._terminate_process()
        if self._on_state_changed:
            self._on_state_changed("stopped")

    def cleanup(self) -> None:
        self.stop()
