from __future__ import annotations

import io
from pathlib import Path
from typing import Literal

from google import genai
from google.genai import types
from PIL import Image

from .config import settings

PCKVisualKind = Literal["portrait", "scene", "handout_sepia", "vtt_map", "token"]
DirectorLens = Literal["guy_ritchie", "tarantino", "tarantino_impact", "wes_anderson"]

PORTRAIT_STYLE_PROMPT = (
    "STRICTLY match the exact grotesque 2D cartoon character card style of 'Podzemelya Chiken Karri' "
    "(artist Vsevolod Fedorov): chest-up bust portrait against a warm golden-brown ochre woven burlap "
    "sackcloth background with soft dark vertical fold shadows; THICK bold black outer cartoon ink outline, "
    "simple clean inner lines, smooth soft airbrushed shading, grotesque humorous cartoon exaggeration, "
    "ZERO photorealism, ZERO fine scratchy crosshatching, ZERO text, ZERO UI numbers."
)

SCENE_BASE_ART_STYLE = (
    "STRICTLY match the 2D hand-drawn indie animation art style of 'Podzemelya Chiken Karri': "
    "anamorphic 2.35:1 widescreen cinema frame with thin black letterbox bars top and bottom, "
    "clean dark pencil-ink outlines, smooth soft airbrushed color gradients, expressive grotesque "
    "2D cartoon faces, ZERO intricate medieval filigree, ZERO scratchy crosshatching, ZERO text."
)

DIRECTOR_LENS_PROMPTS: dict[DirectorLens, str] = {
    "guy_ritchie": (
        "CINEMATOGRAPHY & DIRECTING BY GUY RITCHIE (Snatch / Lock, Stock & Two Smoking Barrels): "
        "Extreme 18mm ultra-wide-angle lens placed right down on the tabletop/crate surface or tilted "
        "at a dynamic 18-degree Dutch angle! Aggressive extreme foreground foreshortening — hands, "
        "tumbling dice, stamps, mugs, or weapons thrust right toward the camera lens; cropped intense "
        "grotesque onlooker faces squeezed onto the far left and right edges of the 2.35:1 frame; "
        "kinetic crime-caper energy and warm smoky backlit halo behind the central schemer."
    ),
    "tarantino": (
        "CINEMATOGRAPHY & DIRECTING BY QUENTIN TARANTINO (Pulp Fiction / Inglourious Basterds / Hateful Eight): "
        "Choose a signature Tarantino camera setup — EITHER an iconic low-angle 'Trunk / Barrel POV' looking "
        "steeply UP from inside an open container/floor at menacing backlit figures pointing a weapon straight "
        "down into the camera lens, OR an extreme 2.35:1 split-diopter Mexican Standoff with a razor-sharp "
        "sweaty profile on one side, an absurd oversized foreground detail (a boot, weapon barrel, or hand) "
        "thrust near the lens, and high-tension crimson-amber dramatic lighting."
    ),
    "tarantino_impact": (
        "CINEMATOGRAPHY & DIRECTING BY QUENTIN TARANTINO (Kill Bill / Django Unchained Action Impact Insert): "
        "SOLID BLAZING CRIMSON-RED impact void (#d90429) completely replacing the room behind the characters! "
        "Extreme tight diagonal Dutch-angle close-up where faces, clenched teeth, and shoulders are boldly "
        "cropped by the top and bottom 2.35:1 frame edges; cool violet-grey dramatic shading on skin; "
        "splayed fingers flung into the foreground corner; diagonal strike/bite/electric-arc motion streaks!"
    ),
    "wes_anderson": (
        "CINEMATOGRAPHY & DIRECTING BY WES ANDERSON (The Grand Budapest Hotel / Fantastic Mr. Fox): "
        "Strict 90-degree planimetric frontal flat composition with obsessive dead-center bilateral symmetry! "
        "Characters stand or sit facing deadpan straight into the camera lens with stone-faced bureaucratic "
        "seriousness inside a theatrical diorama cross-section; props (stamps, teacups, cabbages, halberds) "
        "arranged in deadpan geometric order; muted pastel-ochre, faded sage-teal, and burgundy color harmony "
        "translated into 'Podzemelya Chiken Karri' 2D cartoon ink-and-airbrush rendering."
    ),
}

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
    with Guy Ritchie, Quentin Tarantino (Tension & Kill-Bill Impact), and Wes Anderson lenses.
    """

    MODEL_ID = "gemini-nano-banana-3"

    def __init__(self, api_key: str | None = None) -> None:
        self._api_key = (api_key or settings.gemini_api_key).strip()
        self._ref_pack_dir = settings.data_dir / "style_references" / "user_pck_pack"

    def _load_style_refs(
        self, kind: PCKVisualKind, director_lens: DirectorLens = "guy_ritchie"
    ) -> list[Image.Image]:
        if kind == "scene":
            lens_refs: dict[DirectorLens, list[str]] = {
                "guy_ritchie": [
                    "ref_cine_ritchie_dice.png",
                    "ref_cine_ritchie_lowdoor.png",
                    "ref_scene_hell_metro.png",
                ],
                "tarantino": [
                    "ref_cine_tarantino_shotgun.png",
                    "ref_cine_tarantino_standoff.png",
                    "ref_cine_tarantino_foot.png",
                ],
                "tarantino_impact": [
                    "ref_cine_killbill_cat.png",
                    "ref_cine_killbill_shock.png",
                    "ref_cine_killbill_blade.png",
                ],
                "wes_anderson": [
                    "ref_scene_hell_metro.png",
                    "ref_scene_cage_cauldrons.png",
                    "ref_cine_ritchie_dice.png",
                ],
            }
            filenames = lens_refs[director_lens]
        else:
            mapping: dict[PCKVisualKind, list[str]] = {
                "portrait": ["ref_burlap_yulian.png", "ref_burlap_kvirk.png", "ref_burlap_yarus.png"],
                "token": ["ref_burlap_yulian.png", "ref_burlap_yarus.png"],
                "scene": ["ref_cine_ritchie_dice.png", "ref_cine_tarantino_shotgun.png"],
                "handout_sepia": ["ref_sepia_family.png", "ref_sepia_diploma.png", "ref_sepia_punch.png"],
                "vtt_map": ["ref_vtt_map_clean.png"],
            }
            filenames = mapping.get(kind, [])

        refs: list[Image.Image] = []
        for fname in filenames:
            p = self._ref_pack_dir / fname
            if p.exists():
                refs.append(Image.open(p).convert("RGB"))
        return refs

    async def generate_image(
        self,
        kind: PCKVisualKind,
        subject_prompt: str,
        output_path: Path,
        director_lens: DirectorLens = "guy_ritchie",
        selfie_image: Image.Image | None = None,
        aspect_ratio: str = "1:1",
    ) -> Path:
        client = genai.Client(api_key=self._api_key)
        if kind == "scene":
            style_prefix = f"{SCENE_BASE_ART_STYLE} {DIRECTOR_LENS_PROMPTS[director_lens]}"
        else:
            style_prefix = {
                "portrait": PORTRAIT_STYLE_PROMPT,
                "token": PORTRAIT_STYLE_PROMPT,
                "handout_sepia": SEPIA_HANDOUT_STYLE_PROMPT,
                "vtt_map": VTT_MAP_STYLE_PROMPT,
            }[kind]

        contents: list = [*self._load_style_refs(kind, director_lens=director_lens)]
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
