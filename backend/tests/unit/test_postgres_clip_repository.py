from sectra.adapters.output.persistence.postgres_clip_repository import PostgresClipRepository
from sectra.adapters.output.persistence.postgres_video_repository import PostgresVideoRepository
from sectra.domain.models.clip import Clip
from sectra.domain.models.edl import Edl
from sectra.domain.models.speech import TimeSpan
from sectra.domain.models.transcript import Word
from sectra.domain.models.video import Video


def make_clip(video, start, score):
    span = TimeSpan(start=start, end=start + 20)
    words = [Word(text="hi", start=start + 1, end=start + 1.5)]
    return Clip(
        video_id=video.id,
        title=f"clip at {start}",
        hook="h",
        score=score,
        reason="r",
        start=span.start,
        end=span.end,
        edl=Edl.for_span(span, words),
    )


async def test_replace_list_get_and_cascade(db_sessionmaker):
    videos = PostgresVideoRepository(db_sessionmaker)
    clips = PostgresClipRepository(db_sessionmaker)
    video = Video(title="talk")
    await videos.add(video)

    await clips.replace_for_video(video.id, [make_clip(video, 0, 50)])
    newer = [make_clip(video, 10, 40), make_clip(video, 50, 90)]
    await clips.replace_for_video(video.id, newer)

    listed = await clips.list_for_video(video.id)
    assert [c.score for c in listed] == [90, 40]
    assert await clips.get(newer[0].id) == newer[0]

    await videos.delete(video.id)
    assert await clips.list_for_video(video.id) == []


async def test_timeline_saves_are_compare_and_set(db_sessionmaker):
    from sectra.domain.services import timeline_ops as ops
    from sectra.domain.services.timeline_migration import edl_to_timeline

    videos = PostgresVideoRepository(db_sessionmaker)
    clips = PostgresClipRepository(db_sessionmaker)
    video = Video(title="talk")
    await videos.add(video)
    clip = make_clip(video, 0, 50)
    await clips.replace_for_video(video.id, [clip])

    timeline = edl_to_timeline(clip.edl, video.id)
    timeline, _ = ops.add_text(timeline, "hello", 0, 2)
    assert await clips.save_timeline(clip.id, timeline, 1) == 2
    assert await clips.save_timeline(clip.id, timeline, 1) is None  # stale version
    stored = await clips.get(clip.id)
    assert stored.version == 2 and stored.timeline == timeline

    # Saving the clip's other fields leaves the timeline and version alone.
    stored.title = "renamed"
    stored.timeline, stored.version = None, 1
    await clips.save(stored)
    again = await clips.get(clip.id)
    assert (again.title, again.version, again.timeline) == ("renamed", 2, timeline)
