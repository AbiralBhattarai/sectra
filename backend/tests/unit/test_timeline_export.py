"""A clip edited as a timeline exports through the timeline renderer, end to end on the
headless engine (SQLite, in-process queue, real ffmpeg)."""

import asyncio
import json
import shutil
import subprocess

import pytest

from sectra.config.engine_container import build_engine, engine_settings, running
from sectra.domain.enums.job_status_enum import JobStatus
from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.enums.video_status_enum import VideoStatus
from sectra.domain.exceptions import AppValidationException
from sectra.domain.models.timeline import AssetRef, SpeedStep, Transition
from sectra.domain.models.video import Video
from sectra.domain.services import timeline_ops as ops
from sectra.domain.services.clip_project import project_of
from tests.unit.media_samples import make_video
from tests.unit.test_postgres_clip_repository import make_clip

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


@pytest.fixture
async def engine(tmp_path, monkeypatch):
    monkeypatch.setenv("SECTRA_HOME", str(tmp_path / "home"))
    for key in ("DATABASE_URL", "QUEUE_BACKEND", "DATA_DIR"):
        monkeypatch.delenv(key, raising=False)
    engine = build_engine(engine_settings())
    async with running(engine, fetch_models=False):
        yield engine
    await engine.core.aclose()


async def _finished(engine, job_id, timeout=120):
    for _ in range(timeout * 10):
        job = await engine.core.jobs.get(job_id)
        if job.status in (JobStatus.SUCCEEDED, JobStatus.FAILED):
            return job
        await asyncio.sleep(0.1)
    raise TimeoutError


async def _clip(engine):
    core = engine.core
    video = Video(title="talk", status=VideoStatus.READY, duration=12, width=640, height=360)
    await core.videos.add(video)
    source = core.storage.path(video.id, VideoFile.SOURCE)
    source.parent.mkdir(parents=True, exist_ok=True)
    make_video(source, 640, 360, seconds=12)
    clip = make_clip(video, 0, 50)
    clip.edl.ranges[0].end = 3
    clip.end = 3
    await core.clips.replace_for_video(video.id, [clip])
    return video, clip


async def test_an_edited_timeline_is_what_gets_exported(engine):
    core = engine.core
    video, clip = await _clip(engine)
    timeline = project_of(clip)
    timeline, second = ops.insert_video(timeline, AssetRef(video_id=video.id), 6, 9)
    timeline = ops.set_speed(timeline, second, [SpeedStep(at=0, rate=1.5)])
    timeline = ops.set_transition(timeline, second, Transition(kind="fade", duration=0.4))
    timeline = ops.set_aspect(timeline, "16:9")
    assert await core.clips.save_timeline(clip.id, timeline, clip.version) == 2

    job = await core.clip_export.request_export(clip.id)
    assert "timeline" in job.payload and "edl" not in job.payload
    done = await _finished(engine, job.id)
    assert done.status is JobStatus.SUCCEEDED, done.error

    out = core.storage.export_path(video.id, job.id, "mp4")
    info = json.loads(
        subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=width,height:format=duration",
             "-of", "json", str(out)],
            capture_output=True, check=True, text=True,
        ).stdout
    )  # fmt: skip
    assert (info["streams"][0]["width"], info["streams"][0]["height"]) == (1920, 1080)
    # 3 s + 3 s at ×1.5 - 0.4 s fade
    assert float(info["format"]["duration"]) == pytest.approx(4.6, abs=0.1)
    assert core.storage.export_path(video.id, job.id, "srt").is_file()


async def test_a_clip_never_edited_as_a_timeline_still_exports_its_edl(engine):
    _, clip = await _clip(engine)
    job = await engine.core.clip_export.request_export(clip.id)
    assert "edl" in job.payload and "timeline" not in job.payload


async def test_an_invalid_timeline_is_refused_before_queueing(engine):
    core = engine.core
    video, clip = await _clip(engine)
    timeline, _ = ops.insert_video(project_of(clip), AssetRef(video_id=video.id), 6, 9)
    # Past the end of the 12 s source: only rules catch this, not the model.
    bad = timeline.model_copy(deep=True)
    bad.main.items[-1].source_out = 20
    await core.clips.save_timeline(clip.id, bad, clip.version)
    with pytest.raises(AppValidationException):
        await core.clip_export.request_export(clip.id)


async def test_a_clip_of_a_segmented_video_renders_from_its_segment(engine):
    from sectra.domain.enums.video_footage_enum import VideoFootage
    from sectra.domain.exceptions import FootageMissingException
    from sectra.domain.models.media_asset import MediaAsset, MediaKind

    core = engine.core
    video = Video(
        title="long talk",
        status=VideoStatus.READY,
        duration=3600,
        width=640,
        height=360,
        footage=VideoFootage.SEGMENTS,
    )
    await core.videos.add(video)
    segment = MediaAsset(
        kind=MediaKind.SEGMENT,
        video_id=video.id,
        file="",
        source_start=100,
        source_end=112,
        duration=12,
        width=640,
        height=360,
    )
    path = core.storage.segment_path(video.id, segment.id)
    make_video(path, 640, 360, seconds=12)
    segment.file = core.storage.relative(path)
    await core.assets.add(segment)
    clip = make_clip(video, 102, 50)
    clip.edl.ranges[0].end = 105
    clip.end = 105
    await core.clips.replace_for_video(video.id, [clip])

    job = await core.clip_export.request_export(clip.id)
    assert "timeline" in job.payload  # segmented videos always use the timeline path
    done = await _finished(engine, job.id)
    assert done.status is JobStatus.SUCCEEDED, done.error
    out = core.storage.export_path(video.id, job.id, "mp4")
    duration = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
         str(out)],
        capture_output=True, check=True, text=True,
    ).stdout  # fmt: skip
    assert float(duration) == pytest.approx(3, abs=0.1)

    # Footage outside the segment is refused when the export is asked for.
    far = make_clip(video, 500, 40)
    await core.clips.replace_for_video(video.id, [far])
    with pytest.raises(FootageMissingException):
        await core.clip_export.request_export(far.id)
