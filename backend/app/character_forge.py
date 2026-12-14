from __future__ import annotations

import asyncio
import base64
import io
import logging
import math
import random
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types
from PIL import Image, ImageChops, ImageDraw, ImageFilter
from pydantic import BaseModel, Field

from .campaign_store import CHARACTER_ARCHETYPES
from .config import settings
from .models import CharacterAbility, CharacterStats, GameState, PlayerCharacter
from .nano_banana import NanoBanana3Service
from .prompts import IMMUTABLE_POP_CULTURE_NARRATIVE_LAW

logger = logging.getLogger("dungeon.character_forge")


class ForgedAbilitySpec(BaseModel):
    name: str = Field(description="Смешное и звучное название способности в стиле ПЧК (2-4 слова)")
    description: str = Field(
        description="Понятный игровой эффект на 1 предложение с указанием характеристики или сложности DC"
    )
    charges: int = Field(default=2, description="Количество зарядов на сессию: от 1 до 3")


class ForgedStatsSpec(BaseModel):
    str_mod: int = Field(default=1, description="Модификатор Силы от -1 до 6")
    dex_mod: int = Field(default=2, description="Модификатор Ловкости от -1 до 6")
    con_mod: int = Field(default=1, description="Модификатор Телосложения от -1 до 6")
    int_mod: int = Field(default=0, description="Модификатор Интеллекта от -1 до 6")
    wis_mod: int = Field(default=1, description="Модификатор Мудрости от -1 до 6")
    cha_mod: int = Field(default=2, description="Модификатор Харизмы от -1 до 6")


class GeneratedHeroBlueprint(BaseModel):
    characterName: str = Field(description="Имя героя (оставь имя игрока, если оно задано, иначе придумай колоритное имя ПЧК)")
    raceClass: str = Field(description="Гротескная раса и класс в духе ПЧК (например: Полурослик-коллектор, Эльф-сантехник)")
    backstory: str = Field(
        description="Абсурдная предыстория на 3 коротких предложения, органично связанная с текущей сценой и содержащая узнаваемую поп-культурную отсылку (Закон #0)"
    )
    flaw: str = Field(description="Один смешной бытовой или психологический порок / уязвимость")
    hp: int = Field(default=30, description="Здоровье от 20 до 45")
    ac: int = Field(default=13, description="Класс брони от 10 до 18")
    stats: ForgedStatsSpec = Field(default_factory=ForgedStatsSpec)
    abilities: list[ForgedAbilitySpec] = Field(description="2 или 3 уникальные абсурдные способности героя")
    inventory: list[str] = Field(
        description="3-4 смешных предмета инвентаря, включая 1 предмет-пасхалку из кино/сериалов/мемов/игр",
    )
    statusEffect: str = Field(description="Один короткий смешной стартовый статус (2-3 слова)")
    entranceHook: str = Field(
        description="Комичный и кинематографичный сюжетный хук на 1-2 предложения, КАК ИМЕННО этот герой прямо сейчас врывается в текущую локацию"
    )


AFK_EXCUSES_RU: tuple[str, ...] = (
    "застрял головой в бочке с квашеной капустой и временно не подаёт признаков разума",
    "срочно отошёл в придорожные лопухи пересчитывать медную мелочь",
    "уснул стоя, прислонившись лбом к мокрому столбу таможни",
    "отвлёкся на философский спор с собственным отражением в луже",
    "присел за телегой зашнуровать ботфорты и запутался в ремешках",
)


def decode_selfie_data_url(selfie_data_url: str) -> Image.Image:
    """Decode base64 data URL or raw base64 string into a normalized RGB PIL Image (max 768px)."""
    raw_b64 = selfie_data_url.strip()
    if "," in raw_b64 and raw_b64.lower().startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1]
    img_bytes = base64.b64decode(raw_b64)
    img = Image.open(io.BytesIO(img_bytes)).convert("RGB")

    # Center-crop gently toward square-ish portrait aspect if overly wide/tall, then cap at 768px
    w, h = img.size
    if w > 0 and h > 0:
        aspect = w / h
        if aspect > 1.25:
            new_w = int(h * 1.1)
            left = max(0, (w - new_w) // 2)
            img = img.crop((left, 0, left + new_w, h))
        elif aspect < 0.72:
            new_h = int(w / 0.8)
            top = max(0, int((h - new_h) * 0.25))
            img = img.crop((0, top, w, min(h, top + new_h)))

    img.thumbnail((768, 768), Image.Resampling.LANCZOS)
    return img


def build_alpha_tabletop_token(portrait_path: Path, output_token_path: Path, size: int = 320) -> Path:
    """
    Create a genuine RGBA tabletop RPG VTT token (alpha == 0 everywhere outside the medallion)
    from a ПЧК portrait:
    - Supersampled 2x anti-aliased burnished-gold & dark-iron double bezel with 4 corner rivets.
    - Warm subtle inner vignette framing the hero's caricature bust cleanly with zero stray pixels.
    - Soft outer drop-shadow over transparent alpha channel for tactical stone battlemaps.
    """
    ss = size * 2  # 2x supersampling for razor-crisp circular edges
    src = Image.open(portrait_path).convert("RGB").resize((ss, ss), Image.Resampling.LANCZOS)

    cx = ss * 0.5
    cy = ss * 0.49
    outer_r = ss * 0.435
    gold_outer_r = ss * 0.415
    gold_inner_r = ss * 0.372
    inner_r = ss * 0.354

    canvas = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))

    # 1. Soft outer drop-shadow on transparent alpha background
    shadow = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse(
        (cx - outer_r - 4, cy - outer_r + 12, cx + outer_r + 4, cy + outer_r + 20),
        fill=(0, 0, 0, 175),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=12))
    canvas.alpha_composite(shadow)

    # 2. Outer black-ink cartoon ring + burnished gold ring + inner dark-iron rim
    bezel = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    b_draw = ImageDraw.Draw(bezel)
    b_draw.ellipse((cx - outer_r, cy - outer_r, cx + outer_r, cy + outer_r), fill=(20, 14, 10, 255))
    b_draw.ellipse(
        (cx - gold_outer_r, cy - gold_outer_r, cx + gold_outer_r, cy + gold_outer_r),
        fill=(222, 162, 58, 255),
    )
    # Subtle top-left highlight arc on gold rim
    b_draw.arc(
        (cx - gold_outer_r + 4, cy - gold_outer_r + 4, cx + gold_outer_r - 4, cy + gold_outer_r - 4),
        start=195,
        end=335,
        fill=(252, 218, 134, 235),
        width=6,
    )
    b_draw.ellipse(
        (cx - gold_inner_r, cy - gold_inner_r, cx + gold_inner_r, cy + gold_inner_r),
        fill=(26, 18, 13, 255),
    )

    # 4 decorative riveted studs at 45°, 135°, 225°, 315° (signature ПЧК ironwork motif)
    rivet_orbit = (gold_outer_r + gold_inner_r) * 0.5
    rivet_r = ss * 0.017
    for deg in (45, 135, 225, 315):
        rad = math.radians(deg)
        rx = cx + rivet_orbit * math.cos(rad)
        ry = cy + rivet_orbit * math.sin(rad)
        b_draw.ellipse(
            (rx - rivet_r - 2, ry - rivet_r - 2, rx + rivet_r + 2, ry + rivet_r + 2),
            fill=(22, 15, 10, 255),
        )
        b_draw.ellipse(
            (rx - rivet_r, ry - rivet_r, rx + rivet_r, ry + rivet_r),
            fill=(245, 198, 105, 255),
        )
    canvas.alpha_composite(bezel)

    # 3. Portrait cropped slightly tighter on face/chest & masked inside inner_r
    crop_pad = int(ss * 0.03)
    portrait_zoomed = src.crop((crop_pad, 0, ss - crop_pad, ss - crop_pad * 2)).resize(
        (ss, ss), Image.Resampling.LANCZOS
    )
    disc_mask = Image.new("L", (ss, ss), 0)
    ImageDraw.Draw(disc_mask).ellipse(
        (cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r), fill=255
    )
    portrait_rgba = portrait_zoomed.convert("RGBA")
    portrait_rgba.putalpha(disc_mask)
    canvas.alpha_composite(portrait_rgba)

    # 4. Subtle inner rim shadow for depth
    inner_rim = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    ImageDraw.Draw(inner_rim).ellipse(
        (cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r),
        outline=(18, 12, 8, 145),
        width=8,
    )
    canvas.alpha_composite(inner_rim)

    final_token = canvas.resize((size, size), Image.Resampling.LANCZOS)
    output_token_path.parent.mkdir(parents=True, exist_ok=True)
    final_token.save(output_token_path, format="PNG", optimize=True)
    return output_token_path


class CharacterForgeService:
    """
    Milestone 2 Parallel Character Onboarding Pipeline (10-15s non-blocking):
    - Stream A (gemini-4-hydrogen): Scene-aware JSON hero sheet + absurd ПЧК abilities + entrance hook.
    - Stream B (gemini-nano-banana-3): Selfie-likeness grotesque 2D ПЧК burlap portrait + RGBA VTT token.
    """

    def __init__(self, api_key: str | None = None) -> None:
        self._api_key = (api_key if api_key is not None else settings.gemini_api_key).strip()
        self.nano_banana = NanoBanana3Service(api_key=self._api_key)

    def _pick_fallback_archetype(self, vibe_tags: list[str], existing_count: int) -> dict[str, Any]:
        for tag in vibe_tags:
            for arch in CHARACTER_ARCHETYPES:
                if arch["tag"].lower() in tag.lower() or tag.lower() in arch["tag"].lower():
                    return arch
        return CHARACTER_ARCHETYPES[existing_count % len(CHARACTER_ARCHETYPES)]

    def _fallback_blueprint(
        self,
        real_name: str,
        character_name: str,
        vibe_tags: list[str],
        state: GameState,
    ) -> GeneratedHeroBlueprint:
        arch = self._pick_fallback_archetype(vibe_tags, len(state.players))
        chosen_name = character_name.strip() or arch["defaultName"]
        vibe_str = ", ".join(vibe_tags) if vibe_tags else arch["tag"]
        hooks = [
            f"С треском вышибает дно квашеной бочки прямо посреди локации «{state.currentScene.name}», отряхивает капустный лист с плеча и требует жалобную книгу.",
            f"Вываливается из искрящегося зелёного портала прямо на мокрые доски сцены «{state.currentScene.name}» с надкусанным беляшом и фальшивой печатью барона.",
            f"Вылезает из-под прилавка в локации «{state.currentScene.name}», поправляя плащ, будто стоял здесь в очереди с прошлого вторника.",
        ]
        st = arch["stats"]
        return GeneratedHeroBlueprint(
            characterName=chosen_name,
            raceClass=arch["raceClass"] if not vibe_tags else f"{arch['raceClass']} ({vibe_str})",
            backstory=arch["backstory"],
            flaw=arch["flaw"],
            hp=int(arch["hp"]),
            ac=int(arch["ac"]),
            stats=ForgedStatsSpec(
                str_mod=st["str"],
                dex_mod=st["dex"],
                con_mod=st["con"],
                int_mod=st["int"],
                wis_mod=st["wis"],
                cha_mod=st["cha"],
            ),
            abilities=[
                ForgedAbilitySpec(
                    name=ab["name"],
                    description=ab["description"],
                    charges=int(ab["charges"]),
                )
                for ab in arch["abilities"]
            ],
            inventory=list(arch["inventory"]),
            statusEffect=(arch.get("statusEffects") or ["Запах квашеной капусты"])[0],
            entranceHook=random.choice(hooks),
        )

    async def _generate_blueprint(
        self,
        real_name: str,
        character_name: str,
        vibe_tags: list[str],
        state: GameState,
        selfie_img: Image.Image | None,
        allow_live_api: bool,
    ) -> GeneratedHeroBlueprint:
        if not allow_live_api or not self._api_key:
            return self._fallback_blueprint(real_name, character_name, vibe_tags, state)

        existing_party = (
            ", ".join(f"{p.characterName} ({p.raceClass})" for p in state.players)
            if state.players
            else "пока никого — это первый герой за столом"
        )
        vibe_line = ", ".join(vibe_tags) if vibe_tags else "Случайный абсурдный герой ПЧК"
        name_instruction = (
            f"Игрок выбрал имя персонажа: «{character_name.strip()}» (ОБЯЗАТЕЛЬНО сохрани это имя в characterName!)."
            if character_name.strip()
            else f"Игрок ({real_name}) оставил имя персонажа пустым — придумай дико смешное и запоминающееся имя в духе «Подземелий Чикен Карри»!"
        )

        prompt_text = (
            f"{IMMUTABLE_POP_CULTURE_NARRATIVE_LAW}\n\n"
            f"Ты — Режиссёр и сценарист шоу «Подземелья Чикен Карри». За игровой стол прямо посреди партии "
            f"врывается игрок по имени «{real_name}».\n"
            f"{name_instruction}\n"
            f"Выбранные теги вайба: {vibe_line}.\n"
            f"Текущая кампания: «{state.title}». Текущая сцена: «{state.currentScene.name}» ({state.currentScene.description}).\n"
            f"Сводка сюжета: {state.narrativeSummary}\n"
            f"Уже сидят за столом: {existing_party}.\n"
            f"{'К запросу приложено реальное селфи игрока — дружелюбно и иронично обыграй его вайб/мимику/аксессуары в фэнтези-образе!' if selfie_img else ''}\n\n"
            f"Сгенерируй JSON-карточку героя для системы ПЧК-d20:\n"
            f"- 2-3 уникальные абсурдные способности с понятным эффектом, проверкой DC и зарядами (1-3).\n"
            f"- В предыстории и инвентаре обязательно заложи узнаваемую поп-культурную фишечку (Закон #0), переведённую на фэнтези-язык.\n"
            f"- В entranceHook придумай уморительный, органичный способ появления этого героя прямо сейчас в локации «{state.currentScene.name}»!"
        )

        contents: list[Any] = []
        if selfie_img is not None:
            contents.append(selfie_img)
        contents.append(prompt_text)

        try:
            client = genai.Client(api_key=self._api_key)
            resp = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model=settings.director_fast_model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        temperature=1.0,
                        thinking_config=types.ThinkingConfig(
                            thinking_level=types.ThinkingLevel.LOW
                        ),
                        response_mime_type="application/json",
                        response_schema=GeneratedHeroBlueprint,
                    ),
                ),
                timeout=18.0,
            )
            if resp.parsed and isinstance(resp.parsed, GeneratedHeroBlueprint):
                bp = resp.parsed
            else:
                bp = GeneratedHeroBlueprint.model_validate_json(resp.text or "{}")
            if character_name.strip():
                bp.characterName = character_name.strip()
            return bp
        except Exception as exc:
            logger.warning("Director character blueprint fell back to preset (%s)", exc)
            return self._fallback_blueprint(real_name, character_name, vibe_tags, state)

    async def _generate_portrait_and_token(
        self,
        player_id: str,
        real_name: str,
        character_name: str,
        vibe_tags: list[str],
        selfie_img: Image.Image | None,
        allow_live_api: bool,
        existing_count: int,
    ) -> tuple[str, str, str | None]:
        """Returns (portraitUrl, tokenUrl, likenessPhotoPath)."""
        media_dir = settings.media_dir
        media_dir.mkdir(parents=True, exist_ok=True)

        likeness_rel_path: str | None = None
        if selfie_img is not None:
            selfie_path = media_dir / f"{player_id}_selfie.jpg"
            selfie_img.save(selfie_path, format="JPEG", quality=88)
            likeness_rel_path = f"./data/media/{player_id}_selfie.jpg"

        fallback_arch = self._pick_fallback_archetype(vibe_tags, existing_count)

        # If offline/demo mode AND no selfie was uploaded, reuse pre-generated archetype art padded into an alpha token
        if not allow_live_api or not self._api_key:
            src_portrait_name = Path(fallback_arch["portraitUrl"]).name
            src_portrait_file = media_dir / src_portrait_name
            token_path = media_dir / f"{player_id}_token.png"
            if src_portrait_file.exists():
                await asyncio.to_thread(build_alpha_tabletop_token, src_portrait_file, token_path)
                return fallback_arch["portraitUrl"], f"/media/{token_path.name}", likeness_rel_path
            return fallback_arch["portraitUrl"], fallback_arch["tokenUrl"], likeness_rel_path

        vibe_desc = ", ".join(vibe_tags) if vibe_tags else fallback_arch["raceClass"]
        hero_label = character_name.strip() or real_name.strip() or "Fantasy Adventurer"

        # PRD §7.3 Selfie-to-Portrait prompt tailored to Vsevolod Fedorov's ПЧК burlap card style
        if selfie_img is not None:
            subject_prompt = (
                f"Create a stylized 2D fantasy RPG character portrait based on the person in the last attached "
                f"reference selfie photo. CRITICAL LIKENESS RULE: Preserve the person's recognizable facial features, "
                f"eye shape, eyebrows, nose, mouth/smile, jawline, glasses or facial hair (if present), hair style, "
                f"and natural expression so friends at the gaming table INSTANTLY recognize them, translated into "
                f"Vsevolod Fedorov's grotesque humorous 2D cartoon proportions for 'Podzemelya Chiken Karri'. "
                f"Character role/vibe: {vibe_desc}, hero name: {hero_label}. Dress them in absurd, vivid medieval "
                f"fantasy costume matching '{vibe_desc}' with one witty pop-culture fantasy parody accessory."
            )
        else:
            subject_prompt = (
                f"Expressive grotesque 2D fantasy RPG hero bust portrait for role/vibe '{vibe_desc}' "
                f"(hero '{hero_label}'), vivid funny medieval costume with a witty pop-culture parody accessory, "
                f"charismatic exaggerated facial expression."
            )

        portrait_path = media_dir / f"{player_id}_portrait.png"
        token_path = media_dir / f"{player_id}_token.png"

        try:
            await asyncio.wait_for(
                self.nano_banana.generate_image(
                    kind="portrait",
                    subject_prompt=subject_prompt,
                    output_path=portrait_path,
                    selfie_image=selfie_img,
                    aspect_ratio="1:1",
                ),
                timeout=24.0,
            )
            await asyncio.to_thread(build_alpha_tabletop_token, portrait_path, token_path)
            cache_ts = int(time.time())
            return (
                f"/media/{portrait_path.name}?v={cache_ts}",
                f"/media/{token_path.name}?v={cache_ts}",
                likeness_rel_path,
            )
        except Exception as exc:
            logger.warning("Nano Banana 3 portrait generation fell back to preset (%s)", exc)
            src_portrait_file = media_dir / Path(fallback_arch["portraitUrl"]).name
            if src_portrait_file.exists():
                await asyncio.to_thread(build_alpha_tabletop_token, src_portrait_file, token_path)
                return fallback_arch["portraitUrl"], f"/media/{token_path.name}", likeness_rel_path
            return fallback_arch["portraitUrl"], fallback_arch["tokenUrl"], likeness_rel_path

    async def forge_new_player(
        self,
        real_name: str,
        character_name: str,
        vibe_tags: list[str],
        selfie_data_url: str | None,
        state: GameState,
        player_id: str | None = None,
    ) -> tuple[PlayerCharacter, str]:
        """
        Run character JSON generation and Nano Banana 3 selfie-portrait + alpha-token rendering
        IN PARALLEL so total wall-clock onboarding completes in ~10-15 seconds.
        Returns (PlayerCharacter, entranceHook).
        """
        pid = player_id or f"p_{uuid.uuid4().hex[:8]}"
        selfie_img: Image.Image | None = None
        if selfie_data_url and selfie_data_url.strip():
            try:
                selfie_img = await asyncio.to_thread(decode_selfie_data_url, selfie_data_url)
            except Exception as exc:
                logger.warning("Failed decoding selfie_data_url for %s: %s", pid, exc)

        allow_live = not state.hostSettings.forceDemoMode and bool(self._api_key)
        existing_count = len(state.players)

        blueprint_task = asyncio.create_task(
            self._generate_blueprint(
                real_name=real_name,
                character_name=character_name,
                vibe_tags=vibe_tags,
                state=state,
                selfie_img=selfie_img,
                allow_live_api=allow_live,
            )
        )
        art_task = asyncio.create_task(
            self._generate_portrait_and_token(
                player_id=pid,
                real_name=real_name,
                character_name=character_name,
                vibe_tags=vibe_tags,
                selfie_img=selfie_img,
                allow_live_api=allow_live,
                existing_count=existing_count,
            )
        )

        bp, (portrait_url, token_url, likeness_path) = await asyncio.gather(blueprint_task, art_task)

        def _clamp(v: int, lo: int, hi: int) -> int:
            return max(lo, min(hi, int(v)))

        now = time.time()
        abilities = [
            CharacterAbility(
                id=f"ab_{uuid.uuid4().hex[:6]}",
                name=ab.name,
                description=ab.description,
                charges=_clamp(ab.charges, 1, 3),
                maxCharges=_clamp(ab.charges, 1, 3),
            )
            for ab in (bp.abilities or [])[:3]
        ]
        clamped_hp = _clamp(bp.hp, 20, 45)
        player = PlayerCharacter(
            id=pid,
            realName=real_name.strip() or "Гость",
            characterName=bp.characterName.strip() or "Безымянный Авантюрист",
            raceClass=bp.raceClass,
            backstory=bp.backstory,
            flaw=bp.flaw,
            vibeTags=vibe_tags or [bp.raceClass],
            likenessPhotoPath=likeness_path,
            portraitUrl=portrait_url,
            tokenUrl=token_url,
            hp=clamped_hp,
            maxHp=clamped_hp,
            ac=_clamp(bp.ac, 10, 18),
            goldCoins=1,
            stats=CharacterStats(
                str=_clamp(bp.stats.str_mod, -1, 6),
                dex=_clamp(bp.stats.dex_mod, -1, 6),
                con=_clamp(bp.stats.con_mod, -1, 6),
                int=_clamp(bp.stats.int_mod, -1, 6),
                wis=_clamp(bp.stats.wis_mod, -1, 6),
                cha=_clamp(bp.stats.cha_mod, -1, 6),
            ),
            abilities=abilities,
            inventory=(bp.inventory or ["Деревянная ложка"])[:4],
            statusEffects=[bp.statusEffect] if bp.statusEffect else [],
            entranceHook=bp.entranceHook,
            status="active",
            joinedAt=now,
            lastSeenAt=now,
        )
        return player, bp.entranceHook
