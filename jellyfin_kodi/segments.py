import threading

import xbmc

from .helper import LazyLogger, event, settings, window

LOG = LazyLogger(__name__)

SEGMENT_TYPES_MAP = {
    "Intro": "Introduction",
    "Outro": "Credits",
    "Recap": "Recap",
    "Preview": "Preview",
    "Commercial": "Commercial",
}


# The segments of the playing item as Home window properties, for a skin that
# shows its own skip buttons: jellyfin.segment.<kind>.start and .end in seconds,
# the first segment of each kind, and jellyfin.segment.item, the item they
# belong to, and jellyfin.segment.playing, the file they belong to as
# xbmc.Player().getPlayingFile() names it (a stream URL for add-on paths, the
# library path for direct paths). Once they are set the add-on sends
# NotifyAll(plugin.video.jellyfin, segments): a skin compares
# getPlayingFile() with jellyfin.segment.playing then, to tell the segments
# of the item before from those of the item now playing. They are cleared
# when the item ends or the next one starts.
SKIN_PROPERTY = "jellyfin.segment"
SKIN_KINDS = {
    "Introduction": "intro",
    "Recap": "recap",
    "Credits": "outro",
    "Preview": "preview",
    "Commercial": "commercial",
}
# A skin that shows the skip buttons itself sets this Home window property to
# its add-on id; while that skin is active the add-on shows no skip dialog.
SKIN_HANDLES = "jellyfin.segments.skin"


def _seconds(value):
    return "{:.3f}".format(value).rstrip("0").rstrip(".")


def skin_properties(item_id, segments, playing=""):
    """The Home window properties for SEGMENTS (as _convert_media_segments
    returns them) of ITEM_ID playing as PLAYING: the first segment of each kind."""
    properties = {
        SKIN_PROPERTY + ".item": item_id,
        SKIN_PROPERTY + ".playing": playing,
    }
    first = {}

    for segment in (segments or {}).values():
        kind = SKIN_KINDS.get(segment.get("Type"))
        start, end = segment.get("Start"), segment.get("End")

        if kind is None or start is None or end is None or end <= start:
            continue

        if kind not in first or start < first[kind][0]:
            first[kind] = (start, end)

    for kind, (start, end) in first.items():
        properties["%s.%s.start" % (SKIN_PROPERTY, kind)] = _seconds(start)
        properties["%s.%s.end" % (SKIN_PROPERTY, kind)] = _seconds(end)

    return properties


def set_skin_properties(item_id, segments, playing):
    """PLAYING: the file of ITEM_ID as getPlayingFile() named it at its start."""
    clear_skin_properties()
    properties = skin_properties(item_id, segments, playing)

    for key, value in properties.items():
        window(key, value)

    LOG.info(
        "Segments for the skin: item %s, playing %s, %s",
        item_id,
        playing,
        sorted(
            key[len(SKIN_PROPERTY) + 1 :] for key in properties if key.count(".") == 3
        ),
    )
    event("segments")


def clear_skin_properties():
    window(SKIN_PROPERTY + ".item", clear=True)
    window(SKIN_PROPERTY + ".playing", clear=True)

    for kind in SKIN_KINDS.values():
        window("%s.%s.start" % (SKIN_PROPERTY, kind), clear=True)
        window("%s.%s.end" % (SKIN_PROPERTY, kind), clear=True)


def skin_handles_segments():
    """Whether the active skin shows the skip buttons itself."""
    skin = window(SKIN_HANDLES)
    return bool(skin) and skin == xbmc.getSkinDir()


# The skip dialog is polled every tick, the segments are checked every second.
TICK_MS = 200
TICKS_PER_CHECK = 5


class SegmentChecker(threading.Thread):
    """Checks the media segments of the playing item and owns the skip dialog.

    The player callbacks only update state. Showing, polling and closing the
    skip dialog happens here: waiting in a callback holds up every callback of
    the service, and the dialog's clicks only arrive while this thread sleeps.
    """

    stop_thread = False
    waiting_logged = False

    def __init__(self, player):
        self.player = player
        self.woken = threading.Event()

        threading.Thread.__init__(self)

    def stop(self):
        self.stop_thread = True

    def wake(self):
        """Check the segments at the next tick, e.g. after a seek."""
        self.woken.set()

    def run(self):
        LOG.info("--->[ segment checker ]")
        monitor = xbmc.Monitor()
        tick = 0

        while not self.stop_thread and not monitor.abortRequested():
            if tick == 0 or self.woken.is_set():
                self.woken.clear()
                tick = 0
                self.check_segments()

            try:
                self.player.update_skip_dialog()
            except Exception as e:
                LOG.exception("Error updating the skip dialog: %s", e)

            tick = (tick + 1) % TICKS_PER_CHECK
            xbmc.sleep(TICK_MS)

        LOG.info("---<[ segment checker ]")

    def check_segments(self):
        if not self.player.isPlaying():
            return

        try:
            self.player.track_position()
        except Exception as e:
            LOG.exception("Error tracking the playback position: %s", e)

        if not settings("mediaSegmentsEnabled.bool"):
            return

        try:
            current_file = self.player.get_playing_file()
            if self.player.is_playing_file(current_file):
                item = self.player.get_file_info(current_file)
                current_pos = int(self.player.getTime())
                self.player.check_skip_segments(item, current_pos)
            elif not self.waiting_logged:
                self.waiting_logged = True
                LOG.info("Current file is not yet playing: %s", current_file)

        except Exception as e:
            LOG.exception("Error in segment checker loop: %s", e)
