"""Build hook: put the repository's fonts, characters and music manifest inside the package
(``sectra/assets/``). Building from the source archive they are already there, and
``../assets`` doesn't exist, so nothing is added."""

from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

ASSETS = ("fonts", "characters", "music/manifest.json")


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version: str, build_data: dict) -> None:
        repo_assets = Path(self.root).parent / "assets"
        if not repo_assets.is_dir():
            return
        for name in ASSETS:
            build_data["force_include"][str(repo_assets / name)] = f"sectra/assets/{name}"
