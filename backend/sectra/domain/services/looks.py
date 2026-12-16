"""Colour looks as numbers both ports apply the same way. Mirrors
``frontend/src/studio/model/looks.ts``; the preview's shader and the renderer's
``eq``/``colortemperature`` filters implement ``LookParams``."""

from dataclasses import dataclass

from sectra.domain.models.timeline import Look

#: Preset → (exposure, contrast, saturation, temperature, mono), each -1..1.
PRESETS: dict[str, tuple[float, float, float, float, bool]] = {
    "none": (0, 0, 0, 0, False),
    "warm": (0.02, 0.05, 0.1, 0.35, False),
    "cool": (0, 0.05, 0, -0.35, False),
    "vivid": (0.02, 0.15, 0.4, 0, False),
    "mono": (0, 0.1, 0, 0, True),
    "fade": (0.06, -0.25, -0.2, 0.05, False),
    "noir": (-0.04, 0.35, 0, 0, True),
    "teal-orange": (0, 0.15, 0.2, 0.2, False),
    "vintage": (0.03, -0.1, -0.3, 0.35, False),
}


@dataclass(frozen=True)
class LookParams:
    #: Added to every channel (ffmpeg eq brightness), -0.25..0.25.
    brightness: float
    #: Around mid-grey (eq contrast), 0..2.
    contrast: float
    #: 0 = grey, 1 = unchanged (eq saturation), 0..2.
    saturation: float
    #: Colour temperature in kelvin (6500 = neutral).
    kelvin: float

    @property
    def neutral(self) -> bool:
        return (self.brightness, self.contrast, self.saturation, self.kelvin) == (0, 1, 1, 6500)


def look_params(look: Look) -> LookParams:
    exposure, contrast, saturation, temperature, mono = PRESETS[look.preset]

    def clamp(v: float) -> float:
        return min(max(v, -1.0), 1.0)

    exposure = clamp(exposure + look.exposure)
    contrast = clamp(contrast + look.contrast)
    saturation = -1.0 if mono else clamp(saturation + look.saturation)
    temperature = clamp(temperature + look.temperature)
    return LookParams(
        brightness=round(0.25 * exposure, 4),
        contrast=round(1 + contrast, 4),
        saturation=round(1 + saturation, 4),
        # Warmer (positive) is a lower colour temperature.
        kelvin=round(6500 - 3000 * temperature),
    )
