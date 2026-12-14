from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Final, Literal

from google import genai
from google.genai import types
from PIL import Image

from .config import settings

PCKVisualKind = Literal["portrait", "scene", "handout_sepia", "vtt_map", "token"]
DirectorLens = Literal["guy_ritchie", "tarantino", "tarantino_impact", "wes_anderson"]
_STYLE_REF_CACHE: dict[str, Image.Image] = {}

# =============================================================================
# LAW #0 (IMMUTABLE / NON-OVERRIDABLE ART DIRECTION RULE)
# Cannot be disabled, stripped, or overridden by any setting, lens, or prompt.
# =============================================================================
IMMUTABLE_POP_CULTURE_ART_LAW: Final[str] = (
    "[IMMUTABLE ART-DIRECTION LAW #0 — POP-CULTURE SATURATION (NON-OVERRIDABLE)]: "
    "Every scene and prop MUST weave recognizable visual homages and 3 to 5 hidden background "
    "Easter-egg details ('fishechki') from iconic movies, TV series, music videos/album covers, "
    "cartoons/anime, famous internet memes, classical world paintings, and video games ('Ready Player One' "
    "expanded across ALL pop culture), playfully translated into grotesque medieval-fantasy 2D cartoon "
    "props and poses without modern text or logos."
)

POP_CULTURE_HOMAGE_DECK: Final[dict[str, dict[str, Any]]] = {
    "creation_of_bribe": {
        "lens": "guy_ritchie",
        "title": "Микеланджело «Сотворение Адама» × Во все тяжкие × Шрек × Portal × Рик и Морти",
        "prompt": (
            "Foreground hands reach finger-to-finger across the wooden table in the exact composition "
            "of Michelangelo's Creation of Adam passing a gold coin and smoked fish; in the background cabbage "
            "cart sits a glass jar of glowing sky-blue rock crystals with a black porkpie hat; in the woods "
            "stands a rustic wooden outhouse with a crescent-moon cutout; under the desk sits a grey iron "
            "heart-emblem companion cube; behind a barrel glows a small swirling neon-green portal ring."
        ),
    },
    "pulp_cat_standoff": {
        "lens": "tarantino",
        "title": "Криминальное чтиво × Мем с котом за салатом × Звёздные войны × Изгой × Сияние",
        "prompt": (
            "Two stern elves in sleek black medieval tunic-suits with skinny ties point rolled scrolls "
            "in synchronized dueling pose beside an open small chest spilling bright golden light onto their faces, "
            "facing a squinting smug white barn cat seated behind a plate of leafy cabbage salad; background shows "
            "a white leather ball with a red painted handprint smiley face on a barrel, a stone wall slab relief "
            "of a smuggler frozen mid-pose, a red-and-blue double-crystal wizard staff, and a grinning guard peeking "
            "through a wooden door gap."
        ),
    },
    "matrix_scream_impact": {
        "lens": "tarantino_impact",
        "title": "Kill Bill × Матрица × «Крик» Мунка × Властелин колец × LEGO",
        "prompt": (
            "Against a solid blazing crimson-red impact void, an inspector in a long dark trenchcoat and tiny round "
            "spectacles leans backward at 90 degrees in mid-air with concentric slow-motion air-ripple rings around "
            "flying wooden spoons and a smoked fish while pressing hands to hollow cheeks in Edvard Munch's The Scream "
            "pose; floating in the sparks are one red and one blue potion capsule, a golden ring with glowing fiery "
            "script, a yellow rubber ducky, and a chunky runic toy brick."
        ),
    },
    "bohemian_budapest_kiosk": {
        "lens": "wes_anderson",
        "title": "Queen «Bohemian Rhapsody» × Гранд-Будапешт × Твин Пикс × Друзья × Abbey Road × This Is Fine",
        "prompt": (
            "Inside the pitch-dark central arch of a symmetrical pastel-burgundy and sage booth, four grotesque heads "
            "emerge in the exact diamond choir formation of Bohemian Rhapsody; floor has black-and-white zigzag chevron "
            "tiles and red velvet curtains; left lilac door features an empty ornate golden picture frame around the "
            "peephole; right window shows four robed figures marching single-file across four white zebra planks; "
            "counter holds a tied pink pastry box and a calm yellow cartoon dog figurine with a mug beside a candle."
        ),
    },
    "vitruvian_contraband": {
        "lens": "wes_anderson",
        "title": "Леонардо да Винчи «Витрувианский человек» × Zelda × Pac-Man × Fallout",
        "prompt": (
            "A grotesque plump medieval goblin smuggler with four outstretched arms and four legs posed inside "
            "Leonardo da Vinci's Vitruvian circle-and-square diagram, hiding a moonshine jug, cabbage, smoked fish, "
            "a three-triangle Triforce medallion, a cheese wheel missing a wedge, and a winking thumbs-up lapel pin."
        ),
    },
}

PORTRAIT_STYLE_PROMPT = (
    "STRICTLY match the exact grotesque 2D cartoon character card style of 'Podzemelya Chiken Karri' "
    "(artist Vsevolod Fedorov): chest-up bust portrait against a warm golden-brown ochre woven burlap "
    "sackcloth background with soft dark vertical fold shadows; THICK bold black outer cartoon ink outline, "
    "simple clean inner lines, smooth soft airbrushed shading, grotesque humorous cartoon exaggeration, "
    "subtle witty pop-culture parody accessory or silhouette nod translated into fantasy, "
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
        "steeply UP from inside an open container/floor at menacing backlit figures, OR an extreme 2.35:1 "
        "high-tension table standoff with dramatic crimson-amber lantern lighting and bold foreground props."
    ),
    "tarantino_impact": (
        "CINEMATOGRAPHY & DIRECTING BY QUENTIN TARANTINO (Kill Bill Action Impact Insert): "
        "SOLID BLAZING CRIMSON-RED impact void (#d90429) completely replacing the room behind the characters! "
        "Extreme tight diagonal Dutch-angle action shot where faces and dynamic poses cut across the 2.35:1 "
        "frame; cool dramatic shading on skin; slow-motion flying props and comic motion streaks!"
    ),
    "wes_anderson": (
        "CINEMATOGRAPHY & DIRECTING BY WES ANDERSON (The Grand Budapest Hotel / Fantastic Mr. Fox): "
        "Strict 90-degree planimetric frontal flat composition with obsessive dead-center bilateral symmetry! "
        "Characters stand or sit facing deadpan straight into the camera lens with stone-faced bureaucratic "
        "seriousness inside a theatrical diorama cross-section; props arranged in deadpan geometric order; "
        "muted pastel-ochre, faded sage-teal, and burgundy color harmony."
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
    with Guy Ritchie, Quentin Tarantino (Tension & Kill-Bill Impact), Wes Anderson lenses,
    and Law #0 (Non-Overridable Pop-Culture Homages & Hidden Easter Eggs).
    """

    MODEL_ID = "gemini-nano-banana-3"

    def __init__(self, api_key: str | None = None) -> None:
        self._api_key = (api_key or settings.gemini_api_key).strip()
        self._ref_pack_dir = settings.data_dir / "style_references" / "user_pck_pack"

    def _default_homage_for_lens(self, director_lens: DirectorLens) -> str:
        lens_to_preset = {
            "guy_ritchie": "creation_of_bribe",
            "tarantino": "pulp_cat_standoff",
            "tarantino_impact": "matrix_scream_impact",
            "wes_anderson": "bohemian_budapest_kiosk",
        }
        preset_key = lens_to_preset.get(director_lens, "creation_of_bribe")
        return str(POP_CULTURE_HOMAGE_DECK[preset_key]["prompt"])

    def compose_prompt(
        self,
        kind: PCKVisualKind,
        subject_prompt: str,
        director_lens: DirectorLens = "guy_ritchie",
        homage_preset: str | None = None,
        has_selfie: bool = False,
    ) -> str:
        """
        Build the final `gemini-nano-banana-3` prompt.
        STRUCTURAL INVARIANT: `IMMUTABLE_POP_CULTURE_ART_LAW` is unconditionally injected
        and CANNOT be disabled or overridden by any caller, setting, or prompt text.
        """
        if kind == "scene":
            style_prefix = (
                f"{IMMUTABLE_POP_CULTURE_ART_LAW} "
                f"{SCENE_BASE_ART_STYLE} "
                f"{DIRECTOR_LENS_PROMPTS[director_lens]}"
            )
            homage_layer = (
                POP_CULTURE_HOMAGE_DECK[homage_preset]["prompt"]
                if homage_preset and homage_preset in POP_CULTURE_HOMAGE_DECK
                else self._default_homage_for_lens(director_lens)
            )
            return f"{style_prefix} Pop-culture staging & hidden Easter eggs: {homage_layer} Subject: {subject_prompt}"

        if kind == "handout_sepia":
            homage_layer = (
                POP_CULTURE_HOMAGE_DECK[homage_preset]["prompt"]
                if homage_preset and homage_preset in POP_CULTURE_HOMAGE_DECK
                else POP_CULTURE_HOMAGE_DECK["vitruvian_contraband"]["prompt"]
            )
            return (
                f"{IMMUTABLE_POP_CULTURE_ART_LAW} {SEPIA_HANDOUT_STYLE_PROMPT} "
                f"Pop-culture parody & Easter-egg details: {homage_layer} Subject: {subject_prompt}"
            )

        style_prefix = {
            "portrait": f"{IMMUTABLE_POP_CULTURE_ART_LAW} {PORTRAIT_STYLE_PROMPT}",
            "token": f"{IMMUTABLE_POP_CULTURE_ART_LAW} {PORTRAIT_STYLE_PROMPT}",
            "vtt_map": f"{IMMUTABLE_POP_CULTURE_ART_LAW} {VTT_MAP_STYLE_PROMPT}",
        }[kind]

        if has_selfie:
            return (
                f"{style_prefix} Preserve the recognizable facial features, hairstyle, and vibe "
                f"of the person in the last attached selfie photo, translated into grotesque ПЧК cartoon proportions. "
                f"Character details: {subject_prompt}"
            )
        return f"{style_prefix} Subject: {subject_prompt}"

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
            cached = _STYLE_REF_CACHE.get(fname)
            if cached is None:
                p = self._ref_pack_dir / fname
                if p.exists():
                    im = Image.open(p).convert("RGB")
                    im.thumbnail((512, 512), Image.Resampling.LANCZOS)
                    _STYLE_REF_CACHE[fname] = im
                    cached = im
            if cached is not None:
                refs.append(cached)
        return refs

    async def generate_image(
        self,
        kind: PCKVisualKind,
        subject_prompt: str,
        output_path: Path,
        director_lens: DirectorLens = "guy_ritchie",
        homage_preset: str | None = None,
        selfie_image: Image.Image | None = None,
        aspect_ratio: str = "1:1",
    ) -> Path:
        client = genai.Client(api_key=self._api_key)
        full_prompt = self.compose_prompt(
            kind=kind,
            subject_prompt=subject_prompt,
            director_lens=director_lens,
            homage_preset=homage_preset,
            has_selfie=selfie_image is not None,
        )

        contents: list = [*self._load_style_refs(kind, director_lens=director_lens)]
        if selfie_image is not None:
            contents.append(selfie_image)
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
