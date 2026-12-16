"""MCP tools that edit a clip's project (timeline), op by op, plus templates, imported
media, beats and one-frame previews.

Every edit is one validated op from ``timeline_ops`` saved as one server-side undo step.
Edits take an optional ``version``: pass the version the agent last saw and the edit is
refused if the project changed since (the Studio may be open on it). Each returns the
new version and a compact summary of the timeline."""

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import anyio
from mcp.server.mcpserver import Image, MCPServer

from sectra.adapters.input.mcp.ports import SectraPorts
from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.exceptions import AppValidationException
from sectra.domain.models.edl import Crop, Facecam, Zoom
from sectra.domain.models.project import Project
from sectra.domain.models.speech import TimeSpan
from sectra.domain.models.timeline import (
    AssetRef,
    AudioItem,
    Keyframe,
    Look,
    Placement,
    SpeedStep,
    StickerItem,
    TextItem,
    Timeline,
    Transition,
    VideoItem,
)
from sectra.domain.models.transcript import Word
from sectra.domain.services import timeline_layers as layers
from sectra.domain.services import timeline_ops as ops
from sectra.domain.services.clip_project import with_tracking
from sectra.domain.services.timeline_timing import duration, item_duration

Aspect = Literal["9:16", "4:3", "16:9", "1:1"]
TransitionName = Literal[
    "none", "fade", "dissolve", "wipeleft", "wiperight", "slideup", "slidedown", "zoomin", "blur"
]
LookName = Literal[
    "none", "warm", "cool", "vivid", "mono", "fade", "noir", "teal-orange", "vintage"
]
Animation = Literal["none", "fade", "pop", "slide-up", "typewriter"]
EaseName = Literal["linear", "ease-in", "ease-out", "ease-in-out", "hold"]

#: How long render_frame waits for the worker.
FRAME_TIMEOUT = 120.0


def editing_tools(mcp: MCPServer, ports: SectraPorts) -> None:  # noqa: C901 - a tool list
    async def apply(clip_id: str, change: Callable[[Timeline], Any], version: int | None) -> dict:
        project, extra = await ports.projects.edit(UUID(clip_id), change, version)
        result = _summary(project)
        if isinstance(extra, str):
            result["created"] = extra
        return result

    # --- project ----------------------------------------------------------------------

    @mcp.tool()
    async def get_project(clip_id: str) -> dict:
        """A clip's project: version, frame, length and every track with its items
        (ids, project-time start/duration, what each shows). Read this before editing;
        item ids are what the edit tools take."""
        return _summary(await ports.projects.get(UUID(clip_id)))

    @mcp.tool()
    async def get_timeline(clip_id: str) -> dict:
        """The project's full timeline as JSON (the escape hatch: edit it and send it
        back with put_timeline)."""
        project = await ports.projects.get(UUID(clip_id))
        return {"version": project.version, "timeline": project.timeline.model_dump(mode="json")}

    @mcp.tool()
    async def put_timeline(clip_id: str, timeline: dict, version: int) -> dict:
        """Replace the whole timeline (validated like any edit). ``version`` must be the
        current one (from get_timeline/get_project)."""
        parsed = _parse(Timeline, timeline)
        return _summary(await ports.projects.save(UUID(clip_id), parsed, version))

    @mcp.tool()
    async def undo(clip_id: str) -> dict:
        """Step back one saved change of the project (any change: tools or the Studio)."""
        return _summary(await ports.projects.undo(UUID(clip_id)))

    @mcp.tool()
    async def redo(clip_id: str) -> dict:
        """Re-apply a change undone with undo."""
        return _summary(await ports.projects.redo(UUID(clip_id)))

    @mcp.tool()
    async def create_clip(video_id: str, start: float, end: float, title: str = "") -> dict:
        """A new clip (project) of ``start..end`` seconds of a processed source, made by
        hand: pick your own moment from get_transcript. Returns its project."""
        clip = await ports.clips.create(UUID(video_id), start, end, title)
        return _summary(await ports.projects.get(clip.id))

    @mcp.tool()
    async def set_frame(clip_id: str, aspect: Aspect, version: int | None = None) -> dict:
        """The output frame: 9:16 (Shorts/Reels/TikTok, default), 4:3, 16:9 or 1:1."""
        return await apply(clip_id, lambda t: ops.set_aspect(t, aspect), version)

    # --- footage on the main track (and picture-in-picture) --------------------------

    @mcp.tool()
    async def add_footage(
        clip_id: str,
        source_in: float,
        source_out: float,
        video_id: str | None = None,
        media_id: str | None = None,
        at: float | None = None,
        overlay: bool = False,
        track_id: str | None = None,
        version: int | None = None,
    ) -> dict:
        """Add ``source_in..source_out`` seconds of a source video (``video_id``) or of
        imported media (``media_id``; a photo plays for the span's length).

        - default: main track, inserted at the cut nearest project time ``at`` (end when
          omitted); later clips move along.
        - ``overlay``: a picture-in-picture box from ``at`` on the first free video layer.
        - ``track_id`` (like dropping it in the Studio): the main track's id puts it
          exactly at ``at`` when that space is free (a gap before it plays black); a
          video layer's id puts it there full frame (a new layer if busy); ``"new"`` a
          new video layer on top, full frame.

        Footage of a transcript-first source must be downloaded (fetch_footage) before
        export."""
        asset = _asset(video_id=video_id, media_id=media_id)
        words = await _words(ports, video_id, source_in, source_out) if video_id else []
        if track_id is not None:
            return await apply(
                clip_id,
                lambda t: layers.place_footage(
                    t, asset, source_in, source_out, at or 0.0, track_id, words
                ),
                version,
            )
        return await apply(
            clip_id,
            lambda t: ops.insert_video(
                t, asset, source_in, source_out, at=at, words=words, overlay=overlay
            ),
            version,
        )

    @mcp.tool()
    async def trim_item(
        clip_id: str,
        item_id: str,
        source_in: float | None = None,
        source_out: float | None = None,
        version: int | None = None,
    ) -> dict:
        """Change which footage a video item plays (source seconds). The main track
        closes up around it."""
        return await apply(clip_id, lambda t: ops.trim(t, item_id, source_in, source_out), version)

    @mcp.tool()
    async def split_item(clip_id: str, item_id: str, at: float, version: int | None = None) -> dict:
        """Cut an item in two at project time ``at``; ``created`` is the right half."""
        return await apply(clip_id, lambda t: ops.split(t, item_id, at), version)

    @mcp.tool()
    async def delete_item(clip_id: str, item_id: str, version: int | None = None) -> dict:
        """Remove an item (the main track closes the gap)."""
        return await apply(clip_id, lambda t: ops.delete(t, item_id), version)

    @mcp.tool()
    async def move_item(
        clip_id: str,
        item_id: str,
        index: int | None = None,
        start: float | None = None,
        track_id: str | None = None,
        version: int | None = None,
    ) -> dict:
        """Move an item in time and/or between layers.

        - main-track clips: to project time ``start`` (others stay put; gaps play black)
          or to position ``index`` (0 = first).
        - other items: to ``start``.
        - ``track_id``: onto that layer (``"new"``: a new layer on top), at ``start`` or
          where it is. Video clips move between the main track and video layers (a clip
          lifted off the main track stays full frame); the layer must be free there; a
          layer left empty is removed."""
        if track_id is not None:
            return await apply(
                clip_id, lambda t: layers.move_to_layer(t, item_id, track_id, start), version
            )
        return await apply(
            clip_id, lambda t: ops.move(t, item_id, start=start, index=index), version
        )

    @mcp.tool()
    async def set_layer(
        clip_id: str,
        track_id: str,
        muted: bool | None = None,
        hidden: bool | None = None,
        version: int | None = None,
    ) -> dict:
        """A layer's switches (track ids from get_project): ``muted`` silences it,
        ``hidden`` leaves its picture out of the preview and the export."""
        return await apply(
            clip_id, lambda t: layers.set_layer(t, track_id, muted=muted, hidden=hidden), version
        )

    @mcp.tool()
    async def extract_audio(clip_id: str, item_id: str, version: int | None = None) -> dict:
        """Take a video clip's sound onto its own audio layer (same footage and times) and
        mute the clip, so the sound can be moved, trimmed or faded separately. The clip
        must play at normal speed."""
        return await apply(clip_id, lambda t: layers.extract_audio(t, item_id), version)

    @mcp.tool()
    async def close_gaps(clip_id: str, version: int | None = None) -> dict:
        """Pack the main track's clips back to back (removes every gap)."""
        return await apply(clip_id, ops.close_gaps, version)

    @mcp.tool()
    async def retime_item(
        clip_id: str,
        item_id: str,
        start: float | None = None,
        duration: float | None = None,
        version: int | None = None,
    ) -> dict:
        """When a text, sticker or audio item starts and how long it lasts."""
        return await apply(
            clip_id, lambda t: ops.retime(t, item_id, start=start, duration=duration), version
        )

    @mcp.tool()
    async def set_speed(
        clip_id: str,
        item_id: str,
        rate: float = 1.0,
        ramp: list[dict] | None = None,
        version: int | None = None,
    ) -> dict:
        """Playback speed of a video item: constant ``rate`` (0.25-4), or a ramp: a list
        of {"at": source seconds into the item, "rate": r} starting at 0."""
        steps = [_parse(SpeedStep, s) for s in ramp] if ramp else [SpeedStep(at=0, rate=rate)]
        return await apply(clip_id, lambda t: ops.set_speed(t, item_id, steps), version)

    @mcp.tool()
    async def set_transition(
        clip_id: str,
        item_id: str,
        kind: TransitionName = "dissolve",
        duration: float = 0.5,
        version: int | None = None,
    ) -> dict:
        """The transition into a main-track clip from the one before it ("none"
        removes it). The two clips overlap by ``duration`` seconds."""
        transition = None if kind == "none" else Transition(kind=kind, duration=duration)
        return await apply(clip_id, lambda t: ops.set_transition(t, item_id, transition), version)

    @mcp.tool()
    async def set_volume(
        clip_id: str,
        item_id: str,
        volume: float | None = None,
        fade_in: float | None = None,
        fade_out: float | None = None,
        duck: bool | None = None,
        version: int | None = None,
    ) -> dict:
        """Loudness of a video or audio item (0-2, 1 = as recorded), fades in/out
        (seconds), and for audio: ``duck`` = turn it down under speech."""
        fields = _given(volume=volume, fade_in=fade_in, fade_out=fade_out, duck=duck)
        return await apply(clip_id, lambda t: ops.update(t, item_id, **fields), version)

    # --- look, framing, motion -------------------------------------------------------

    @mcp.tool()
    async def set_look(
        clip_id: str,
        item_id: str,
        preset: LookName = "none",
        exposure: float = 0,
        contrast: float = 0,
        saturation: float = 0,
        temperature: float = 0,
        version: int | None = None,
    ) -> dict:
        """Colour of a video item: a filter preset plus adjustments, each -1..1
        (temperature > 0 is warmer)."""
        look = Look(
            preset=preset,
            exposure=exposure,
            contrast=contrast,
            saturation=saturation,
            temperature=temperature,
        ).model_dump()
        return await apply(clip_id, lambda t: ops.update(t, item_id, look=look), version)

    @mcp.tool()
    async def set_crop(
        clip_id: str,
        item_id: str,
        x: float = 0.5,
        y: float = 0.5,
        scale: float = 1.0,
        version: int | None = None,
    ) -> dict:
        """How a video item's picture fills the frame: the centre (fractions of the
        source) and zoom (≥ 1) of the crop window."""
        crop = Crop(x=x, y=y, scale=scale)
        return await apply(clip_id, lambda t: _framing(t, item_id, crop=crop), version)

    @mcp.tool()
    async def set_layout(
        clip_id: str,
        item_id: str,
        layout: Literal["single", "split", "facecam"],
        facecam_x: float = 0.85,
        facecam_y: float = 0.85,
        facecam_scale: float = 3.0,
        version: int | None = None,
    ) -> dict:
        """Special layouts of a video item: "split" stacks the source's left half over
        its right half (two-person calls); "facecam" shows gameplay with the streamer's
        camera (source window at facecam_x/y, zoom facecam_scale) in a corner box."""
        facecam = (
            Facecam(x=facecam_x, y=facecam_y, scale=facecam_scale) if layout == "facecam" else None
        )
        return await apply(
            clip_id,
            lambda t: _framing(t, item_id, split_screen=layout == "split", facecam=facecam),
            version,
        )

    @mcp.tool()
    async def set_zooms(
        clip_id: str, item_id: str, zooms: list[dict], version: int | None = None
    ) -> dict:
        """Zoom-ins on a video item: a list of {"start", "end" (source seconds), "scale"
        1-2, "ramp" seconds (0 = punch-in)}, sorted and not overlapping. [] clears."""
        parsed = [_parse(Zoom, z) for z in zooms]
        return await apply(clip_id, lambda t: _framing(t, item_id, zooms=parsed), version)

    @mcp.tool()
    async def auto_zoom(clip_id: str, version: int | None = None) -> dict:
        """Place zoom-ins automatically on every main-track clip from a source (punch-ins
        on sentence changes, pushes on loud moments and the payoff)."""
        project = await ports.projects.get(UUID(clip_id))
        found: dict[str, list[Zoom]] = {}
        for item in project.timeline.main.items:
            if item.asset.video_id != project.video_id:
                continue
            span = [TimeSpan(start=item.source_in, end=item.source_out)]
            found[item.id] = await ports.clips.auto_zoom(project.clip_id, span)

        def change(t: Timeline) -> Timeline:
            for item_id, zooms in found.items():
                t = _framing(t, item_id, zooms=zooms)
            return t

        return await apply(clip_id, change, version)

    @mcp.tool()
    async def set_placement(
        clip_id: str,
        item_id: str,
        x: float = 0.5,
        y: float = 0.5,
        scale: float = 1.0,
        rotation: float = 0,
        opacity: float = 1,
        version: int | None = None,
    ) -> dict:
        """Where a layer sits (picture-in-picture, text, sticker): centre as fractions of
        the frame, width as a fraction of the frame width, rotation in degrees,
        opacity 0-1."""
        placement = Placement(
            x=x, y=y, scale=scale, rotation=rotation, opacity=opacity
        ).model_dump()
        return await apply(clip_id, lambda t: ops.update(t, item_id, placement=placement), version)

    @mcp.tool()
    async def set_keyframe(
        clip_id: str,
        item_id: str,
        at: float,
        x: float = 0.5,
        y: float = 0.5,
        scale: float = 1.0,
        rotation: float = 0,
        opacity: float = 1,
        ease: EaseName = "ease-in-out",
        version: int | None = None,
    ) -> dict:
        """Animate a layer: its placement at ``at`` seconds after the item starts.
        Between keyframes values move with the earlier keyframe's ``ease``."""
        frame = Keyframe(
            at=at,
            placement=Placement(x=x, y=y, scale=scale, rotation=rotation, opacity=opacity),
            ease=ease,
        )
        return await apply(clip_id, lambda t: ops.set_keyframe(t, item_id, frame), version)

    @mcp.tool()
    async def remove_keyframe(
        clip_id: str, item_id: str, at: float, version: int | None = None
    ) -> dict:
        """Remove the keyframe at ``at`` seconds after the item starts."""
        return await apply(clip_id, lambda t: ops.remove_keyframe(t, item_id, at), version)

    # --- text, stickers, audio -------------------------------------------------------

    @mcp.tool()
    async def add_text(
        clip_id: str,
        text: str,
        start: float,
        duration: float,
        style: Literal["title", "label"] = "title",
        x: float = 0.5,
        y: float = 0.12,
        animation_in: Animation = "pop",
        animation_out: Animation = "fade",
        version: int | None = None,
    ) -> dict:
        """A text layer (hook line, label) over project time ``start`` for ``duration``
        seconds; "title" is big on a dark box, "label" smaller with a shadow."""
        return await apply(
            clip_id,
            lambda t: ops.add_text(
                t,
                text,
                start,
                duration,
                style=style,
                placement=Placement(x=x, y=y).model_dump(),
                animation_in=animation_in,
                animation_out=animation_out,
            ),
            version,
        )

    @mcp.tool()
    async def edit_text(
        clip_id: str,
        item_id: str,
        text: str | None = None,
        style: Literal["title", "label"] | None = None,
        animation_in: Animation | None = None,
        animation_out: Animation | None = None,
        version: int | None = None,
    ) -> dict:
        """Change a text layer's words, style or animations."""
        fields = _given(
            text=text, style=style, animation_in=animation_in, animation_out=animation_out
        )
        return await apply(clip_id, lambda t: ops.update(t, item_id, **fields), version)

    @mcp.tool()
    async def add_sticker(
        clip_id: str,
        media_id: str,
        start: float,
        duration: float,
        x: float = 0.5,
        y: float = 0.5,
        scale: float = 0.3,
        rotation: float = 0,
        version: int | None = None,
    ) -> dict:
        """An imported image (import_media) over the video, e.g. a logo or emoji PNG."""
        placement = Placement(x=x, y=y, scale=scale, rotation=rotation).model_dump()
        return await apply(
            clip_id,
            lambda t: ops.add_sticker(
                t, _asset(media_id=media_id), start, duration, placement=placement
            ),
            version,
        )

    @mcp.tool()
    async def add_audio(
        clip_id: str,
        start: float = 0,
        duration: float | None = None,
        music: str | None = None,
        media_id: str | None = None,
        video_id: str | None = None,
        source_in: float = 0,
        track_id: str | None = None,
        volume: float = 0.6,
        duck: bool = True,
        loop: bool = True,
        fade_in: float = 0,
        fade_out: float = 1.0,
        version: int | None = None,
    ) -> dict:
        """Sound from project time ``start`` for ``duration`` seconds (default: to the
        end): music (a file from list_music), imported audio (``media_id``, e.g. a
        voiceover) or the sound of a source video (``video_id``, from ``source_in``
        seconds into it). ``duck`` turns it down under speech. It goes on audio layer
        ``track_id`` when given (it must be free there), else the first free one."""
        asset = _asset(music=music, media_id=media_id, video_id=video_id)

        def change(t: Timeline) -> Any:
            length = duration if duration is not None else max(ops_duration(t) - start, 0.5)
            return ops.add_audio(
                t,
                asset,
                start,
                length,
                track_id=track_id,
                source_in=source_in,
                volume=volume,
                duck=duck,
                loop=loop,
                fade_in=fade_in,
                fade_out=fade_out,
            )

        return await apply(clip_id, change, version)

    @mcp.tool()
    async def set_captions(
        clip_id: str,
        style: Literal["bold-highlight", "clean", "boxed", "none"] | None = None,
        y: float | None = None,
        x: float | None = None,
        version: int | None = None,
    ) -> dict:
        """Caption look for the whole project ("none" hides them) and position: ``y`` is
        the bottom of the caption block as a fraction of the height (0.1-1), ``x`` its
        centre across (0-1, 0.5 = middle). Captions are burned in only by the export."""

        def change(t: Timeline) -> Timeline:
            copy = t.model_copy(deep=True)
            data = copy.captions.model_dump()
            if style is not None:
                data["style"] = style
            if y is not None:
                data["y"] = y
            if x is not None:
                data["x"] = x
            copy.captions = _parse(type(copy.captions), data)
            return copy

        return await apply(clip_id, change, version)

    @mcp.tool()
    async def edit_caption_words(
        clip_id: str, item_id: str, text: str, version: int | None = None
    ) -> dict:
        """Fix the caption words of a video item: ``text`` replaces them word for word
        (same number of words keeps every timing; otherwise times are spread evenly
        over the item's speech)."""
        return await apply(clip_id, lambda t: _rewrite_words(t, item_id, text), version)

    @mcp.tool()
    async def caption_imported_clips(
        clip_id: str, timeout: float = 900, version: int | None = None
    ) -> dict:
        """Caption words for the project's imported video clips that have none:
        transcribes each file (once) and puts its words on every item that plays it."""
        project = await ports.projects.get(UUID(clip_id))
        wanted = {
            item.asset.asset_id
            for track in project.timeline.tracks
            for item in track.items
            if isinstance(item, VideoItem) and item.asset.asset_id and not item.words
        }
        found: dict[UUID, list] = {}
        for asset_id in wanted:
            transcript = await ports.media.transcript(asset_id)
            if transcript is None:
                job = await ports.media.request_transcript(asset_id)
                await _wait(ports, job.id, timeout)
                transcript = await ports.media.transcript(asset_id)
            found[asset_id] = [
                w for s in (transcript.segments if transcript else []) for w in s.words
            ]

        def change(t: Timeline) -> Timeline:
            t = t.model_copy(deep=True)
            for track in t.tracks:
                for item in track.items:
                    if (
                        isinstance(item, VideoItem)
                        and item.asset.asset_id in found
                        and not item.words
                    ):
                        item.words = found[item.asset.asset_id]
            return t

        return await apply(clip_id, change, version)

    # --- beats -------------------------------------------------------------------------

    @mcp.tool()
    async def detect_beats(source: str, timeout: float = 120) -> dict:
        """The beat grid of a music file ("music:<file>") or imported audio (media id),
        detecting it first if needed. Returns beat times in seconds."""
        beats = await ports.media.beats(source)
        if beats is None:
            job = await ports.media.request_beats(source)
            await _wait(ports, job.id, timeout)
            beats = await ports.media.beats(source)
        return {"source": source, "beats": beats, "count": len(beats or [])}

    @mcp.tool()
    async def snap_to_beats(
        clip_id: str,
        audio_item_id: str | None = None,
        snap_cuts: bool = True,
        tolerance: float = 0.3,
        version: int | None = None,
    ) -> dict:
        """Mark the beats of the project's music (an audio item; the first one when
        omitted) on the timeline and, with ``snap_cuts``, shorten main-track clips so
        each cut lands on a beat up to ``tolerance`` seconds earlier. Run detect_beats on
        that music first."""
        project = await ports.projects.get(UUID(clip_id))
        audio = [i for t in project.timeline.tracks for i in t.items if isinstance(i, AudioItem)]
        chosen = (
            next((a for a in audio if a.id == audio_item_id), None)
            if audio_item_id
            else (audio[0] if audio else None)
        )
        if chosen is None:
            raise AppValidationException("Add music first (add_audio)")
        source = f"music:{chosen.asset.music}" if chosen.asset.music else str(chosen.asset.asset_id)
        beats = await ports.media.beats(source)
        if beats is None:
            raise AppValidationException(f"Run detect_beats on {source} first")
        marks = [
            chosen.start + b - chosen.source_in
            for b in beats
            if chosen.source_in <= b <= chosen.source_in + chosen.duration
        ]

        def change(t: Timeline) -> Timeline:
            t = ops.set_beats(t, marks)
            return ops.snap_cuts_to_beats(t, tolerance) if snap_cuts else t

        return await apply(clip_id, change, version)

    # --- tracking ------------------------------------------------------------------------

    @mcp.tool()
    async def apply_tracking(clip_id: str, job_id: str, version: int | None = None) -> dict:
        """Use a finished track_faces job: the main-track clips from that source follow
        whoever is speaking."""
        tracking = await ports.tracking.tracking_result(UUID(job_id))
        project = await ports.projects.get(UUID(clip_id))

        def change(t: Timeline) -> Timeline:
            return with_tracking(t, project.video_id, tracking)

        return await apply(clip_id, change, version)

    # --- templates -------------------------------------------------------------------

    @mcp.tool()
    async def list_templates() -> list[str]:
        """Saved templates (a project's rhythm, looks, text and music without footage)."""
        return await ports.projects.list_templates()

    @mcp.tool()
    async def save_template(clip_id: str, name: str) -> dict:
        """Save a project's structure as a template to reuse on other clips."""
        return {"name": await ports.projects.save_template(UUID(clip_id), name)}

    @mcp.tool()
    async def apply_template(clip_id: str, name: str) -> dict:
        """Recut a project's footage, in order, into a template's slots (keeps its
        transitions, speeds, looks, text and music). Undo restores the old cut."""
        return _summary(await ports.projects.apply_template(UUID(clip_id), name))

    # --- media + preview -------------------------------------------------------------

    @mcp.tool()
    async def import_media(path: str) -> dict:
        """Import a local video, image (PNG keeps transparency: stickers) or audio file
        (voiceover, sound effect, music) for projects. Follow the job with wait_for_job;
        list_media then shows its id."""
        file = Path(path).expanduser()
        if not file.is_absolute() or not file.is_file():
            raise ValueError(f"No such file: {path} (give an absolute path)")
        job = await ports.media.add_upload(file.name, _chunks(file))
        return {"job_id": str(job.id), "status": job.status.value}

    @mcp.tool()
    async def list_media() -> dict:
        """Imported media (id, kind, name, length, size) and imports still running."""
        items, pending = await ports.media.list()
        return {
            "items": [
                {
                    "id": str(a.id),
                    "kind": a.kind.value,
                    "name": a.name,
                    "duration": round(a.duration, 3),
                    "size": [a.width, a.height] if a.width else None,
                    "has_audio": a.has_audio,
                }
                for a in items
            ],
            "pending": [
                {"job_id": str(j.id), "status": j.status.value, "error": j.error} for j in pending
            ],
        }

    @mcp.tool()
    async def render_frame(clip_id: str, at: float = 0) -> Image:
        """Render the project's frame at project time ``at`` with the real renderer (the
        exported video will look exactly like this). Use it to check an edit."""
        job = await ports.exports.request_frame(UUID(clip_id), at)
        await _wait(ports, job.id, FRAME_TIMEOUT)
        path = await ports.exports.frame_file(job.id)
        return Image(data=await anyio.Path(path).read_bytes(), format="png")


# --- helpers -----------------------------------------------------------------------------


def ops_duration(timeline: Timeline) -> float:
    return duration(timeline)


async def _wait(ports: SectraPorts, job_id: UUID, timeout: float) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        job = await ports.jobs.get(job_id)
        if job.status.value == "succeeded":
            return
        if job.status.value in ("failed", "cancelled"):
            raise AppValidationException(f"{job.type.value} failed: {job.error}")
        if loop.time() > deadline:
            raise TimeoutError(f"Job {job_id} is still {job.status.value}; is the worker up?")
        await asyncio.sleep(0.25)


async def _words(ports: SectraPorts, video_id: str, start: float, end: float) -> list[Word]:
    try:
        path = await ports.videos.media_path(UUID(video_id), VideoFile.TRANSCRIPT)
    except Exception:
        return []
    data = json.loads(await anyio.Path(path).read_text(encoding="utf-8"))
    return [
        Word.model_validate(w)
        for s in data.get("segments", [])
        for w in s.get("words", [])
        if start <= w["start"] and w["end"] <= end
    ]


async def _chunks(file: Path, size: int = 1 << 20):
    async with await anyio.open_file(file, "rb") as f:
        while chunk := await f.read(size):
            yield chunk


def _asset(
    video_id: str | None = None, media_id: str | None = None, music: str | None = None
) -> AssetRef:
    if sum(v is not None for v in (video_id, media_id, music)) != 1:
        raise AppValidationException("Give exactly one source (video_id, media_id or music)")
    return AssetRef(
        video_id=UUID(video_id) if video_id else None,
        asset_id=UUID(media_id) if media_id else None,
        music=music,
    )


def _framing(timeline: Timeline, item_id: str, **fields: Any) -> Timeline:
    _, item = ops.find(timeline, item_id)
    if not isinstance(item, VideoItem):
        raise AppValidationException("Only video items have framing")
    framing = item.framing.model_copy(update=fields)
    return ops.update(timeline, item_id, framing=framing.model_dump())


def _rewrite_words(timeline: Timeline, item_id: str, text: str) -> Timeline:
    _, item = ops.find(timeline, item_id)
    if not isinstance(item, VideoItem):
        raise AppValidationException("Only video items have caption words")
    new = text.split()
    old = item.words
    if not new:
        words: list[dict] = []
    elif len(new) == len(old):
        words = [{**w.model_dump(), "text": n} for w, n in zip(old, new, strict=True)]
    else:
        start = old[0].start if old else item.source_in
        end = old[-1].end if old else item.source_out
        step = (end - start) / len(new)
        words = [
            {
                "text": n,
                "start": round(start + k * step, 3),
                "end": round(start + (k + 1) * step, 3),
            }
            for k, n in enumerate(new)
        ]
    return ops.update(timeline, item_id, words=words)


def _given(**fields: Any) -> dict[str, Any]:
    picked = {k: v for k, v in fields.items() if v is not None}
    if not picked:
        raise AppValidationException("Nothing to change")
    return picked


def _parse(model: type, data: Any) -> Any:
    try:
        return model.model_validate(data)
    except ValueError as exc:
        raise AppValidationException(str(exc).splitlines()[0] + ": " + str(exc)[:400]) from exc


def _summary(project: Project) -> dict:
    t = project.timeline
    return {
        "clip_id": str(project.clip_id),
        "version": project.version,
        "aspect": t.aspect.value,
        "duration": round(duration(t), 3),
        "captions": t.captions.style.value,
        "beats": len(t.beats),
        "can_undo": project.can_undo,
        "tracks": [
            {
                "id": track.id,
                "kind": track.kind,
                "layer": label,
                **({"muted": True} if track.muted else {}),
                **({"hidden": True} if track.hidden else {}),
                "items": [_item(item) for item in track.items],
            }
            for track, label in zip(t.tracks, _layer_labels(t), strict=True)
        ],
    }


_LAYER_NAMES = {"main": "Video", "overlay": "Video", "audio": "Audio", "text": "Text",
                "sticker": "Stickers"}  # fmt: skip


def _layer_labels(t: Timeline) -> list[str]:
    """The Studio's lane names: "Video 1" (main), "Video 2"…, "Audio 1"…; a later layer
    draws on top."""
    totals: dict[str, int] = {}
    for track in t.tracks:
        name = _LAYER_NAMES[track.kind]
        totals[name] = totals.get(name, 0) + 1
    counts: dict[str, int] = {}
    labels = []
    for track in t.tracks:
        name = _LAYER_NAMES[track.kind]
        counts[name] = counts.get(name, 0) + 1
        numbered = name in ("Video", "Audio") or totals[name] > 1
        labels.append(f"{name} {counts[name]}" if numbered else name)
    return labels


def _item(item: Any) -> dict:
    out: dict[str, Any] = {
        "id": item.id,
        "type": item.type,
        "start": round(item.start, 3),
        "duration": round(item_duration(item), 3),
    }
    if isinstance(item, VideoItem):
        out["source"] = _source(item.asset)
        out["in"], out["out"] = round(item.source_in, 3), round(item.source_out, 3)
        if len(item.speed) > 1 or item.speed[0].rate != 1:
            out["speed"] = [(s.at, s.rate) for s in item.speed]
        if item.gap:
            out["gap"] = round(item.gap, 3)
        if item.transition_in:
            out["transition"] = f"{item.transition_in.kind} {item.transition_in.duration}s"
        if not item.look.is_neutral:
            out["look"] = item.look.preset
        if item.framing.zooms:
            out["zooms"] = len(item.framing.zooms)
        if item.framing.tracking:
            out["tracking"] = True
        if item.keyframes:
            out["keyframes"] = len(item.keyframes)
        out["words"] = " ".join(w.text for w in item.words)[:160]
    elif isinstance(item, TextItem):
        out["text"], out["style"] = item.text, item.style.value
    elif isinstance(item, StickerItem):
        out["source"] = _source(item.asset)
    elif isinstance(item, AudioItem):
        out["source"] = _source(item.asset)
        out["volume"], out["duck"] = item.volume, item.duck
    return out


def _source(asset: AssetRef) -> str:
    if asset.video_id:
        return f"video:{asset.video_id}"
    if asset.asset_id:
        return f"media:{asset.asset_id}"
    return f"music:{asset.music}"
