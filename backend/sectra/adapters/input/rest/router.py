from fastapi import APIRouter

from sectra.adapters.input.rest import (
    backgrounds,
    clips,
    events,
    exports,
    health,
    jobs,
    media,
    music,
    projects,
    stories,
    tracking,
    videos,
)


def build_router() -> APIRouter:
    router = APIRouter()
    router.include_router(health.router)
    router.include_router(jobs.router)
    router.include_router(events.router)
    router.include_router(videos.router)
    router.include_router(clips.router)
    router.include_router(music.router)
    router.include_router(exports.router)
    router.include_router(tracking.router)
    router.include_router(stories.router)
    router.include_router(backgrounds.router)
    router.include_router(projects.router)
    router.include_router(media.router)
    return router
