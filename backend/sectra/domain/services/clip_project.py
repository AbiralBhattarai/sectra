"""A clip's project: its stored timeline, or one derived from its EDL until the clip is
first edited as a timeline."""

from uuid import UUID

from sectra.domain.models.clip import Clip
from sectra.domain.models.edl import Tracking
from sectra.domain.models.speech import TimeSpan
from sectra.domain.models.timeline import AudioItem, Timeline, VideoItem
from sectra.domain.services.timeline_migration import edl_to_timeline


def project_of(clip: Clip) -> Timeline:
    if clip.timeline is not None:
        return clip.timeline
    # Derived anew on every read: ids must come out the same each time, so an edit can
    # name an item it saw in an earlier read.
    timeline = edl_to_timeline(clip.edl, clip.video_id)
    n = 0
    for track in timeline.tracks:
        track.id = f"{clip.id.hex[:8]}t{n:03x}"
        n += 1
        for item in track.items:
            item.id = f"{clip.id.hex[:8]}i{n:03x}"
            n += 1
    return timeline


def source_videos(timeline: Timeline) -> set[UUID]:
    """Every source video the timeline shows or plays (audio items can play a video's
    sound, e.g. audio extracted from a clip onto its own track)."""
    return {
        item.asset.video_id
        for track in timeline.tracks
        for item in track.items
        if isinstance(item, (VideoItem, AudioItem)) and item.asset.video_id is not None
    }


def footprint(timeline: Timeline, video_id: UUID) -> TimeSpan | None:
    """The stretch of ``video_id`` the main track plays (first in to last out)."""
    spans = [
        (i.source_in, i.source_out)
        for i in timeline.main.items
        if isinstance(i, VideoItem) and i.asset.video_id == video_id
    ]
    if not spans:
        return None
    return TimeSpan(start=min(a for a, _ in spans), end=max(b for _, b in spans))


def with_tracking(timeline: Timeline, video_id: UUID, tracking: Tracking) -> Timeline:
    """Main-track clips of ``video_id`` follow the tracked speakers (split screen and
    facecam off: they exclude tracking)."""
    copy = timeline.model_copy(deep=True)
    for item in copy.main.items:
        if isinstance(item, VideoItem) and item.asset.video_id == video_id:
            item.framing.tracking = tracking
            item.framing.split_screen = False
            item.framing.facecam = None
    return copy


def music_files(timeline: Timeline) -> set[str]:
    return {
        item.asset.music
        for track in timeline.tracks
        for item in track.items
        if getattr(item, "asset", None) is not None and item.asset.music is not None
    }


def imported_assets(timeline: Timeline) -> set[UUID]:
    """Ids of imported media (videos, photos, stickers, audio) the timeline uses."""
    return {
        item.asset.asset_id
        for track in timeline.tracks
        for item in track.items
        if getattr(item, "asset", None) is not None and item.asset.asset_id is not None
    }


def narration_video(timeline: Timeline) -> UUID | None:
    """The story whose lip sync drives the narrator: the first clip's video."""
    if timeline.character is None or not timeline.main.items:
        return None
    return timeline.main.items[0].asset.video_id
