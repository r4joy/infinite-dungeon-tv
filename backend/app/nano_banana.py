from __future__ import annotations

import io
from pathlib import Path
from typing import Literal

from google import genai
from google.genai import types
from PIL import Image

from .config import settings

PCKVisualKind = Literal["portrait", "scene", "handout_sepia", "vtt_map", "token"]

PORTRAIT_STYLE_PROMPT = (
    "STRICTLY match the exact grotesque 2D cartoon character card style of 'Podzemelya Chiken Karri' "
    "(artist Vsevolod Fedorov): chest-up bust portrait against a warm golden-brown ochre woven burlap "
    "sackcloth background with soft dark vertical fold shadows; THICK bold black outer cartoon ink outline, "
    "simple clean inner lines, smooth soft airbrushed shading, grotesque humorous cartoon exaggeration, "
    "ZERO photorealism, ZERO fine scratchy crosshatching, ZERO text, ZERO UI numbers."
)

SCENE_STYLE_PROMPT = (
    "STRICTLY match the 2D indie animation frame style of 'Podzemelya Chiken Karri': cinematic 2.35:1 "
    "widescreen medium shot with thin black letterbox bars top and bottom, broad simple 2D cartoon shapes, "
    "minimal clean dark pencil-ink outlines, smooth soft airbrushed color gradients, dramatic warm amber-orange "
    "fire/lantern glow against deep smoky wine-brown and dusk shadows, softly blurred foreground framing element, "
    "ZERO intricate filigree, ZERO woodgrain crosshatching, ZERO text."
)

SEPIA_HANDOUT_STYLE_PROMPT = (
    "STRICTLY match the monochrome warm sepia stipple-and-charcoal grain cartoon illustration style of "
    "'Podzemelya Chiken Karri' flashback and prop inserts: warm sepia brown-and-cream monochrome palette, "
    "grainy pencil/charcoal stipple shading, grotesque cartoon exaggeration, dark sepia vignette, ZERO text."
)

VTT_MAP_STYLE_PROMPT = (
    "STRICTLY match the minimalist top-down 2D VTT tabletop schematic battlemap style of 'Podzemelya Chiken Karri': "
    "plain flat solid light warm-grey stone background (#c6c4bf), architectural walls drawn strictly top-down as "
    "flat dark charcoal-grey shapes (#3d3d3d) with THICK BOLD black cartoon outlines (5px) and simple stone cracks, "
    "chunky flat 2D cartoon props, ZERO trees/grass, ZERO isometric perspective, ZERO tokens, ZERO text."
)


class NanoBanana3Service:
    """
    Unified image generation pipeline locked 100% onto `gemini-nano-banana-3`
    for portraits (from selfies or presets), tokens, widescreen scenes, speculative forks,
    sepia handouts, and VTT battlemaps, conditioned on local ПЧК style-reference packs.
    """

    MODEL_ID = "gemini-nano-banana-3"

    def __init__(self, api_key: str | None = None) -> None:
        self._api_key = (api_key or settings.gemini_api_key).strip()
        self._ref_pack_dir = settings.data_dir / "style_references" / "user_pck_pack"

    def _load_style_refs(self, kind: PCKVisualKind) -> list[Image.Image]:
        mapping: dict[PCKVisualKind, list[str]] = {
            "portrait": ["ref_burlap_yulian.png", "ref_burlap_kvirk.png", "ref_burlap_yarus.png"],
            "token": ["ref_burlap_yulian.png", "ref_burlap_yarus.png"],
            "scene": ["ref_scene_hell_metro.png", "ref_scene_cage_cauldrons.png"],
            "handout_sepia": ["ref_sepia_family.png", "ref_sepia_diploma.png", "ref_sepia_punch.png"],
            "vtt_map": ["ref_vtt_map_clean.png"],
        }
        refs: list[Image.Image] = []
        for fname in mapping.get(kind, []):
            p = self._ref_pack_dir / fname
            if p.exists():
                refs.append(Image.open(p).convert("RGB"))
        return refs

    async def generate_image(
        self,
        kind: PCKVisualKind,
        subject_prompt: str,
        output_path: Path,
        selfie_image: Image.Image | None = None,
        aspect_ratio: str = "1:1",
    ) -> Path:
        client = genai.Client(api_key=self._api_key)
        style_prefix = {
            "portrait": PORTRAIT_STYLE_PROMPT,
            "token": PORTRAIT_STYLE_PROMPT,
            "scene": SCENE_STYLE_PROMPT,
            "handout_sepia": SEPIA_HANDOUT_STYLE_PROMPT,
            "vtt_map": VTT_MAP_STYLE_PROMPT,
        }[kind]

        contents: list = [*self._load_style_refs(kind)]
        if selfie_image is not None:
            contents.append(selfie_image)
            full_prompt = (
                f"{style_prefix} Preserve the recognizable facial features, hairstyle, and vibe "
                f"of the person in the last attached selfie photo, translated into grotesque ПЧК cartoon proportions. "
                f"Character details: {subject_prompt}"
            )
        else:
            full_prompt = f"{style_prefix} Subject: {subject_prompt}"
        contents.append(full_prompt)

        resp = await client.aio.models.generate_content(
            model=self.MODEL_ID,
            contents=contents,
            config=types.GenerateContentConfig(
                response_modalities=[types.Modality.IMAGE],
                image_config=types.ImageConfig(aspect_ratio=aspect_ratio),
            ),
        )
        for part in resp.candidates[0].content.parts:
            if part.inline_data and part.inline_data.data:
                img = Image.open(io.BytesIO(part.inline_data.data))
                output_path.parent.mkdir(parents=True, exist_ok=True)
                img.save(output_path, format="PNG", optimize=True)
                return output_path
        raise RuntimeError("gemini-nano-banana-3 returned no image data")
