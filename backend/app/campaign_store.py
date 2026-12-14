from __future__ import annotations

import json
import random
import uuid
from pathlib import Path

from .config import settings
from .models import (
    CharacterAbility,
    CharacterStats,
    GameState,
    HandoutCard,
    MapEntity,
    MapGrid,
    PlayerCharacter,
    SceneCameraShot,
    SceneState,
)

# Preset comic archetypes for instant 1-step join in Milestone 1 (Milestone 2 adds live selfie + Hydrogen generation)
CHARACTER_ARCHETYPES: list[dict] = [
    {
        "tag": "Алкаш-маг",
        "defaultName": "Архимаг Валера",
        "raceClass": "Маг-самоучка третьего разряда",
        "backstory": "Отчислен из Академии Тайных Искусств за перегонку казенного зелья маны в хреновуху. Колдует через граненый стакан.",
        "flaw": "Не может произнести заклинание без тоста",
        "portraitUrl": "/media/hero_mage.png",
        "tokenUrl": "/media/hero_mage.png",
        "hp": 26,
        "ac": 12,
        "stats": {"str": -1, "dex": 2, "con": 2, "int": 5, "wis": 1, "cha": 3},
        "abilities": [
            {
                "id": "ab_fire_breath",
                "name": "Дыхание Перегара",
                "description": "Конус пламени 3 метра при наличии факела (DC 14 Телосложение).",
                "charges": 2,
                "maxCharges": 2,
            },
            {
                "id": "ab_toast",
                "name": "Очаровательный Тост",
                "description": "Сбивает агрессию гуманоида философским вопросом о бытии.",
                "charges": 2,
                "maxCharges": 2,
            },
        ],
        "inventory": ["Посох-штопор", "Фляга сомнительного эликсира", "Справка из вытрезвителя"],
    },
    {
        "tag": "Следопыт с паразитом",
        "defaultName": "Витя Мамонтов",
        "raceClass": "Охотник-следопыт с паразитом",
        "backstory": "Нарушил нормы санпина в эльфийских болотах и завел телепатического червя Дружка в животе. Дружок умнее Вити.",
        "flaw": "Спорит вслух со своим животом в самый неподходящий момент",
        "portraitUrl": "/media/hero_ranger.png",
        "tokenUrl": "/media/hero_ranger.png",
        "hp": 32,
        "ac": 14,
        "stats": {"str": 2, "dex": 4, "con": 2, "int": 0, "wis": 4, "cha": 1},
        "abilities": [
            {
                "id": "ab_worm",
                "name": "Выпустить Дружка",
                "description": "Паразит высовывается и читает постыдные мысли цели (DC 14 Мудрость).",
                "charges": 2,
                "maxCharges": 2,
            },
            {
                "id": "ab_slap",
                "name": "Оглушение вяленым хариусом",
                "description": "Меткий бросок сушеной рыбы с преимуществом в ближнем бою.",
                "charges": 3,
                "maxCharges": 3,
            },
        ],
        "inventory": ["Арбалет на изоленте", "Вяленый хариус", "Банка рассола для Дружка"],
    },
    {
        "tag": "Душный паладин",
        "defaultName": "Сэр Душнислав",
        "raceClass": "Паладин ЖЭКа Света",
        "backstory": "Принес обет соблюдать строительные СНиПы и моральный кодекс в каждом подземелье. Носит с собой книгу жалоб весом 12 кг.",
        "flaw": "Обязан выписать устный выговор перед первой атакой",
        "portraitUrl": "/media/hero_paladin.png",
        "tokenUrl": "/media/hero_paladin.png",
        "hp": 38,
        "ac": 17,
        "stats": {"str": 4, "dex": -1, "con": 3, "int": 1, "wis": 2, "cha": 3},
        "abilities": [
            {
                "id": "ab_audit",
                "name": "Внеплановая Проверка",
                "description": "Враг парализован стыдом за отсутствие лицензии злодея (DC 15 Харизма).",
                "charges": 2,
                "maxCharges": 2,
            },
            {
                "id": "ab_shield",
                "name": "Броня Бюрократии",
                "description": "Поглощает удар толстым томом Уложения о Пошлинах.",
                "charges": 2,
                "maxCharges": 2,
            },
        ],
        "inventory": ["Двуручная печать «ОТКАЗАНО»", "Рулетка освященная", "Чистый бланк протокола"],
    },
    {
        "tag": "Хитрый гоблин",
        "defaultName": "Шнырь Капустный",
        "raceClass": "Гоблин-решала с рынка",
        "backstory": "Трижды продавал один и тот же мост троллю, стражникам и самому барону. Скрывается от всех троих в одной телеге.",
        "flaw": "Не может пройти мимо блестящей ложки, даже если она проклята",
        "portraitUrl": "/media/hero_goblin.png",
        "tokenUrl": "/media/hero_goblin.png",
        "hp": 25,
        "ac": 15,
        "stats": {"str": 0, "dex": 5, "con": 1, "int": 3, "wis": 1, "cha": 4},
        "abilities": [
            {
                "id": "ab_pockets",
                "name": "Мелкие товары: придумай сам",
                "description": "Достает из бездонного пиджака любую бытовую ерунду дешевле 5 медяков.",
                "charges": 3,
                "maxCharges": 3,
            },
            {
                "id": "ab_cologne",
                "name": "Удушающий одеколон «Князь»",
                "description": "Ослепляет всех в радиусе двух шагов элитным ароматом спирта и хвои.",
                "charges": 2,
                "maxCharges": 2,
            },
        ],
        "inventory": ["Кинжал для колбасы", "Фальшивая грамота посла", "Три золотых зуба (не свои)"],
    },
]


def build_default_campaign() -> GameState:
    starter_handout = HandoutCard(
        id="handout_customs_01",
        title="Схема досмотра «Витрувианский Контрабандист» и список запрещенки",
        bodyText=(
            "1. Капуста квашеная громко хрустящая и синие кристаллы алхимика Гейзенберга.\n"
            "2. Самогон баронский «Слеза Вепря» (крепость выше 70 рун — «Ты не пройдешь!»).\n"
            "3. Незадекларированные Кольца Всевластия, кубы-компаньоны и сырные круги Пак-Мана.\n"
            "Штраф за провоз: заморозка в каменном карбоните или 40 золотых."
        ),
        imageUrl="/media/handout_scroll.png",
        homageTitle="Леонардо да Винчи «Витрувианский человек» × Zelda × Pac-Man × Fallout",
        easterEggs=[
            "Леонардо да Винчи «Витрувианский человек» — четверорукий гоблин в круге и квадрате",
            "The Legend of Zelda — медальон Трифорса на поясе гоблина",
            "Pac-Man — головка сыра без треугольного сектора в кармане",
            "Fallout — значок подмигивающего Vault-Boy с пальцем вверх на лацкане",
        ],
    )

    scene = SceneState(
        id="scene_01",
        name="Таможенная застава Высших Эльфов",
        description=(
            "Туманный вечер у речного пирса. Перед шлагбаумом дымится ваша телега с капустой и синими "
            "кристаллами, за столом инспектор Эльфанаэл тянет белую перчатку навстречу взятке, а вокруг "
            "спрятаны десятки культовых артефактов из кино, живописи, мемов и игр."
        ),
        backgroundImageUrl="/media/scene_customs_ritchie.png",
        activeLens="guy_ritchie",
        cameraShots=[
            SceneCameraShot(
                id="shot_ritchie",
                lens="guy_ritchie",
                label="Гай Ричи (Сотворение взятки)",
                imageUrl="/media/scene_customs_ritchie.png",
                homageTitle="Микеланджело «Сотворение Адама» × Во все тяжкие × Шрек × Portal × Рик и Морти",
                easterEggs=[
                    "Микеланджело «Сотворение Адама» — передача монеты и леща кончиками пальцев",
                    "«Во все тяжкие» — банка синих кристаллов, шляпа и очки Хайзенберга в капусте",
                    "«Шрек» — деревянный туалет с полумесяцем в лесу за пирсом",
                    "Portal — серый куб-компаньон с розовым сердечком под столом",
                    "«Рик и Морти» — зеленый вихревой портал за бочкой у воды",
                ],
            ),
            SceneCameraShot(
                id="shot_tarantino",
                lens="tarantino",
                label="Тарантино (Чтиво и Кот)",
                imageUrl="/media/scene_customs_tarantino.png",
                homageTitle="Криминальное чтиво × Мем с котом за салатом × Звёздные войны × Изгой",
                easterEggs=[
                    "«Криминальное чтиво» — дуэт эльфов в черных костюмах и светящийся золотом ларец",
                    "Мем «Женщина орёт на кота» — довольный белый кот за тарелкой капустного салата",
                    "«Звёздные войны» — контрабандист в каменном карбоните на стене и красно-синий посох-меч",
                    "«Изгой» (Cast Away) — волейбольный мяч Уилсон с красной ладонью на бочке",
                    "«Сияние» — безумно улыбающийся стражник в проеме деревянной двери",
                ],
            ),
            SceneCameraShot(
                id="shot_impact",
                lens="tarantino_impact",
                label="Kill Bill (Нео-Эльф и Крик)",
                imageUrl="/media/scene_customs_impact.png",
                homageTitle="Kill Bill × Матрица × «Крик» Мунка × Властелин колец × LEGO",
                easterEggs=[
                    "«Матрица» — уклонение Bullet-Time в плаще и очках Нео от летящих ложек («Ложки нет»)",
                    "Эдвард Мунк «Крик» — ладони на щеках и гримаса ужаса инспектора",
                    "«Матрица» — красная и синяя капсулы выбора в воздухе",
                    "«Властелин колец» — Кольцо Всевластия с огненными эльфийскими рунами",
                    "Желтая резиновая уточка и рунический кубик LEGO (критический урон стопе!)",
                ],
            ),
            SceneCameraShot(
                id="shot_anderson",
                lens="wes_anderson",
                label="Уэс Андерсон (Богемский КПП)",
                imageUrl="/media/scene_customs_anderson.png",
                homageTitle="Queen «Bohemian Rhapsody» × Гранд-Будапешт × Твин Пикс × Друзья × Abbey Road",
                easterEggs=[
                    "Queen «Bohemian Rhapsody» — четыре поющих головы эльфов ромбом в темноте",
                    "«Друзья» — золотая рамка вокруг глазка на сиреневой двери Моники",
                    "«Твин Пикс» — черно-белый зигзагообразный пол и красные бархатные шторы",
                    "The Beatles «Abbey Road» — четыре фигуры шагают по зебре на мосту в окне",
                    "«Отель Гранд-Будапешт» и мем «This Is Fine» — розовая коробка Mendl's и желтый пес у свечи",
                ],
            ),
        ],
        discoveredEasterEggs=[],
        mapGrid=MapGrid(
            enabled=True,
            mapImageUrl="/media/scene_customs_map.png",
            entities=[
                MapEntity(id="npc_elfanael", type="enemy", name="Инспектор Эльфанаэл", hp=28, maxHp=28, x=58, y=44),
                MapEntity(id="npc_guard_1", type="enemy", name="Сонный громила", hp=18, maxHp=18, x=58, y=59),
            ],
        ),
        activeHandout=None,
    )

    return GameState(
        campaignId="camp_001",
        title="Пропавший самогон барона",
        episodeNumber=1,
        phase="playing",
        mood="tavern",
        currentScene=scene,
        players=[],
        handoutHistory=[starter_handout],
        narrativeSummary=(
            "Отряд авантюристов по наводке трактирщика угнал со двора барона телегу с капустой, "
            "на дне которой спрятан заветный бочонок элитного самогона «Слеза Вепря». "
            "Чтобы сбыть груз в вольном порту, нужно пересечь мост через реку Гнилушку, "
            "где несет службу высокомерная эльфийская таможня."
        ),
        recentTranscript=[],
    )


class CampaignStore:
    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or settings.campaigns_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.state: GameState = self.load_or_create("camp_001")

    def _state_file(self, campaign_id: str) -> Path:
        folder = self.base_dir / campaign_id
        folder.mkdir(parents=True, exist_ok=True)
        return folder / "state.json"

    def load_or_create(self, campaign_id: str = "camp_001") -> GameState:
        path = self._state_file(campaign_id)
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                state = GameState.model_validate(raw)
                # Reset transient floor locks on fresh server boot
                state.floor.activeSpeakerId = None
                state.floor.activeCharacterName = None
                state.floor.activeRealName = None
                state.floor.musicDucked = False
                self.state = state
                return state
            except Exception:
                pass
        self.state = build_default_campaign()
        self.save()
        return self.state

    def reset_campaign(self) -> GameState:
        self.state = build_default_campaign()
        self.save()
        return self.state

    def save(self) -> None:
        path = self._state_file(self.state.campaignId)
        payload = self.state.model_dump(by_alias=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def upsert_player(
        self,
        real_name: str,
        character_name: str = "",
        vibe_tags: list[str] | None = None,
        player_id: str | None = None,
    ) -> tuple[PlayerCharacter, bool]:
        """Return (player, is_new). Reconnects existing player if player_id matches."""
        if player_id:
            for existing in self.state.players:
                if existing.id == player_id:
                    existing.status = "active"
                    if real_name.strip():
                        existing.realName = real_name.strip()
                    if character_name.strip():
                        existing.characterName = character_name.strip()
                    self.save()
                    return existing, False

        tags = vibe_tags or []
        chosen_archetype = None
        for tag in tags:
            for arch in CHARACTER_ARCHETYPES:
                if arch["tag"].lower() in tag.lower() or tag.lower() in arch["tag"].lower():
                    chosen_archetype = arch
                    break
            if chosen_archetype:
                break

        if chosen_archetype is None:
            idx = len(self.state.players) % len(CHARACTER_ARCHETYPES)
            chosen_archetype = CHARACTER_ARCHETYPES[idx]

        pid = player_id or f"p_{uuid.uuid4().hex[:8]}"
        final_char_name = character_name.strip() or chosen_archetype["defaultName"]
        player = PlayerCharacter(
            id=pid,
            realName=real_name.strip() or "Игрок",
            characterName=final_char_name,
            raceClass=chosen_archetype["raceClass"],
            backstory=chosen_archetype["backstory"],
            flaw=chosen_archetype["flaw"],
            vibeTags=tags or [chosen_archetype["tag"]],
            portraitUrl=chosen_archetype["portraitUrl"],
            tokenUrl=chosen_archetype["tokenUrl"],
            hp=chosen_archetype["hp"],
            maxHp=chosen_archetype["hp"],
            ac=chosen_archetype["ac"],
            goldCoins=1,
            stats=CharacterStats.model_validate(chosen_archetype["stats"]),
            abilities=[CharacterAbility.model_validate(a) for a in chosen_archetype["abilities"]],
            inventory=list(chosen_archetype["inventory"]),
            statusEffects=[random.choice(["Запах капусты", "Легкий мандраж", "Бодрость духа"])],
            status="active",
        )
        self.state.players.append(player)
        self.sync_player_map_entity(player)
        self.save()
        return player, True

    def sync_player_map_entity(self, player: PlayerCharacter) -> None:
        """Ensure player has an up-to-date MapEntity on the VTT map grid without overlapping party slots."""
        for ent in self.state.currentScene.mapGrid.entities:
            if ent.id == player.id:
                ent.name = player.characterName
                ent.hp = player.hp
                ent.maxHp = player.maxHp
                return

        # Unlimited table grid placement on the party approach side of the VTT map
        player_index = next(
            (idx for idx, p in enumerate(self.state.players) if p.id == player.id),
            max(0, len(self.state.players) - 1),
        )
        col = player_index % 3
        row = (player_index // 3) % 4
        x_pos = min(48.0, 22.0 + col * 10.5 + (row % 2) * 2.5)
        y_pos = min(78.0, 32.0 + row * 13.0)
        self.state.currentScene.mapGrid.entities.append(
            MapEntity(
                id=player.id,
                type="player",
                name=player.characterName,
                hp=player.hp,
                maxHp=player.maxHp,
                x=x_pos,
                y=y_pos,
            )
        )

    def register_forged_player(self, player: PlayerCharacter) -> PlayerCharacter:
        """Insert or replace a newly forged hero in GameState and sync their VTT map token."""
        replaced = False
        for idx, existing in enumerate(self.state.players):
            if existing.id == player.id:
                self.state.players[idx] = player
                replaced = True
                break
        if not replaced:
            self.state.players.append(player)
        self.sync_player_map_entity(player)
        self.save()
        return player

