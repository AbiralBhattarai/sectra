from sectra.adapters.output.persistence.postgres_video_repository import PostgresVideoRepository
from sectra.adapters.output.persistence.sql_media_asset_repository import SqlMediaAssetRepository
from sectra.domain.enums.video_footage_enum import VideoFootage
from sectra.domain.models.media_asset import MediaAsset, MediaKind
from sectra.domain.models.video import Video


async def test_add_list_and_cascade(db_sessionmaker):
    videos = PostgresVideoRepository(db_sessionmaker)
    assets = SqlMediaAssetRepository(db_sessionmaker)
    video = Video(title="talk", footage=VideoFootage.SEGMENTS)
    await videos.add(video)
    assert (await videos.get(video.id)).footage is VideoFootage.SEGMENTS

    first = MediaAsset(
        kind=MediaKind.SEGMENT,
        video_id=video.id,
        file="videos/x/segments/a.mp4",
        source_start=10,
        source_end=70,
        duration=60,
        width=1920,
        height=1080,
    )
    other = MediaAsset(kind=MediaKind.IMAGE, file="media/star.png", duration=5, has_audio=False)
    await assets.add(first)
    await assets.add(other)
    assert await assets.get(first.id) == first
    assert await assets.list_for_video(video.id, MediaKind.SEGMENT) == [first]
    assert await assets.list_for_video(video.id, MediaKind.AUDIO) == []

    await videos.delete(video.id)
    assert await assets.get(first.id) is None
    assert await assets.get(other.id) == other
    await assets.delete(other.id)
    assert await assets.get(other.id) is None
