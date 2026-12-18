"""Seed рекомендаций по выбору (SelectionRecommendation, Markdown) и правил выбора.

Заполняет:
- SelectionRecommendation — тексты рекомендаций для пар источник→приёмник;
- AccessorySlot — слот «lsb → cable-gland» (разворот КВ у БКВ);
- DerivationRule — lsb.cable_gland_thread_id → cable-gland.thread_id;
- DerivationRule — global.temp_min ≤ -40 → fitting-thread-pipe.pipe_material_id = нерж.

Идемпотентно (update_or_create по уникальным ключам).

Run: python manage.py seed_selection_recommendations
"""
from django.core.management.base import BaseCommand

from core.models import EquipmentType
from configurator.models import SelectionRecommendation, AccessorySlot, DerivationRule

# (source_code | None, target_code, title, markdown_text)
RECOMMENDATIONS = [
    (
        "directional-valve",
        "cable-gland",
        "Кабельный ввод для соленоидного клапана",
        """Выбор кабельного ввода для соленоидного клапана зависит от условий эксплуатации, категории взрывоопасности зоны и диаметра кабеля.

## Бронированный или небронированный кабель (нужен ли металлорукав)

- **Бронированный** (КВБбШвнг(А)-LS / -ХЛ): открытые площадки, эстакады, траншеи, взрывоопасные зоны (ПУЭ, ГОСТ IEC 60079-14). Нужен ввод под броню (двойное уплотнение + зажим брони).
- **Небронированный** (КВВГнг / КВВГЭнг / МКЭШвнг): внутри помещений, в шкафах, без механических воздействий.
  - В металлорукаве (РЗ-ЦХ в ПВХ): последний участок от лотка/трубы до клапана — нужен ввод с резьбой под фитинг рукава либо ввод, уплотняющий сам кабель.
- Для цепей **Ex ia** — чаще небронированный экранированный кабель (синяя оболочка) в лотке/рукаве, либо бронированный с синей полосой.

## Диаметр кабеля

- 24 В DC — падение напряжения на длинных трассах → при длине >100–150 м увеличивать сечение жил (типовое 1,5–2,5 мм²).
- 220 В AC — падение не критично; типовое 0,75–1,5 мм² (обычно 1,5 мм²).
- Количество жил: обычно 3 (фаза/плюс, ноль/минус, PE) или 2 (цепь Ex ia).

## Ориентировочные наружные диаметры (3 жилы)

| Кабель | 3×1,0 | 3×1,5 | 3×2,5 |
|---|---|---|---|
| Небронированный | ~8,5–9,5 мм | ~9,0–10,5 мм | ~10,5–12,0 мм |
| Бронированный | — | ~13,5–15,5 мм | ~14,5–17,0 мм |

## Уточнить для точного подбора

- Марку кабеля (наличие брони/рукава и сечение).
- Наличие взрывозащиты у клапана (Ex d / Ex e / Ex ia).
- Присоединительную резьбу на катушке (обычно М20×1,5, G1/2 или 1/2" NPT).""",
    ),
    (
        "lsb",
        "cable-gland",
        "Кабельный ввод для БКВ",
        """Выбор кабельного ввода для блока концевых выключателей (БКВ) зависит от числа жил (число/тип датчиков), схемы подключения и вида взрывозащиты.

## Число жил → диаметр кабеля → резьба ввода

| Датчики | Жилы | Ø неброн. | Ø брон. | Резьба |
|---|---|---|---|---|
| 2 NAMUR / 2 геркона | 4–5 | ~9–11 мм | ~14–16 мм | М20×1,5 (G1/2, 1/2" NPT) |
| 2 микропереключателя (SPDT) | 3–6 | ~9–12 мм | ~14–17 мм | М20×1,5 |
| 2 индуктивных 3-пров. | 4 | ~9–10,5 мм | ~14–15,5 мм | М20×1,5 |
| 3–4 датчика | 7–12 | ~12–15 мм | ~17–21 мм | **М25×1,5 (G3/4)** |

Многожильный бронированный кабель (10×1,0/1,5) достигает 17–20 мм — ввод М20 (обжим до 13–14 мм) не подойдёт, закладывайте **М25×1,5**.

## 1 или 2 ввода

- **1 рабочий ввод + 1 заглушка** — если клапан подключается отдельным кабелем напрямую из шкафа/коробки, или на ручных кранах без клапана.
- **2 рабочих ввода (транзит)** — магистральный кабель (7×1,5 / 10×1,0) + короткая перемычка (2–3 жилы) на клапан.

## Взрывозащита

- NAMUR (Ex ia): ввод Ex e или Ex i (синяя гайка/маркировка).
- Микропереключатели/3-пров. (Ex d): корпус Ex d → вводы с сертификацией Ex d (или барьерные с заливкой).
- Пылевая Ex tb: вводы Ex tb + IP66, между корпусом и вводом уплотнительное кольцо.

## Резюме

- 2 датчика без транзита: 1 ввод М20 + 1 заглушка М20.
- 2 датчика с транзитом / 3–4 датчика: 2 ввода — основной М25 + отходящий М20 (или заглушка вместо второго).""",
    ),
    (
        "directional-valve",
        "fitting-thread-pipe",
        "Фитинги и импульсные трубки",
        """Выбор фитингов и трубок строится от условий эксплуатации (температура, взрывоопасность), затем от резьбы порта и расхода воздуха.

## Материал трубки и фитинга

| Условия | Трубка | Фитинг |
|---|---|---|
| Ex или t < -40 °C (до -60 °C) | Нерж. сталь AISI 316/316L (6×1, 8×1, 10×1, 12×1,5 мм) | Обжимные с двумя кольцами (Swagelok/Hy-Lok/Parker A-LOK) из AISI 316 |
| Общепром, -20…+60 °C | PA11/PA12 или PU | Цанговые из никелированной латуни / технополимера |
| Умеренно холодный, до -40 °C | Морозостойкий PA12 или PTFE | С накидной гайкой или цанги с морозостойкими уплотнениями (VMQ/EPDM) |

## Прямой или угловой

- **Прямые** — на ФР, на соленоидах (трубка перпендикулярно корпусу), на длинных участках нерж. трубки.
- **Угловые (90°)** — на пневмоприводах (порты A/B) и позиционерах, где нужен поворот вдоль корпуса.
- Для нерж. трубок удобнее прямой фитинг + трубогиб (радиус ≥ 3–4 Ø); угловые — только в стеснённых местах.

## Диаметр трубки по резьбе порта

| Резьба порта | Нерж. трубка | Пластик |
|---|---|---|
| G1/8" / 1/8" NPT | 6 мм (1/4") | 6 мм |
| G1/4" / 1/4" NPT | 6–8 мм | 8 мм |
| G3/8" / 3/8" NPT | 10–12 мм | 10–12 мм |
| G1/2" / 1/2" NPT | 12–16 мм | 12–14 мм |

## Резьба G против NPT

- G (BSPP) — европейские/российские: фитинг с уплотнительным кольцом у торца.
- NPT — американские/нефтегазовые: герметизация по виткам (ФУМ/анаэробный герметик), кольцо не нужно.
- G1/4" и 1/4" NPT **не взаимозаменяемы**.""",
    ),
    (
        "directional-valve",
        "fitting-silencer",
        "Глушитель",
        """Глушитель ставится на порты выхлопа (R/S).

- Резьба — та же, что у пневмовыхода клапана (порт 3 и/или 5), исполнение наружная (outer).
- Для 5/2 — два глушителя (порты 3 и 5); для 3/2 — один (порт 3).
- Подбирается по резьбе порта; материал корпуса — по исполнению (общепром/Ex).""",
    ),
    (
        "directional-valve",
        "fitting-plug",
        "Заглушка",
        """Заглушка закрывает неиспользуемый порт.

- Резьба — та же, что у пневмовыхода клапана.
- При даунгрейде 5/2 → 3/2 глушатся порты 4 и 5 (B и S).
- Исполнение наружная (outer).""",
    ),
]


class Command(BaseCommand):
    help = "Seed SelectionRecommendation (Markdown) + selection rules"

    def handle(self, *args, **options):
        self._seed_accessory_slot()
        self._seed_rules()
        self._seed_recommendations()

    def _seed_accessory_slot(self):
        lsb = EquipmentType.objects.filter(code="lsb").first()
        cg = EquipmentType.objects.filter(code="cable-gland").first()
        if not lsb or not cg:
            self.stdout.write(self.style.WARNING("lsb/cable-gland types not found; skip slot"))
            return
        slot, created = AccessorySlot.objects.update_or_create(
            code="lsb-cable-gland",
            defaults={
                "source_type": lsb,
                "role": "cable_gland",
                "equipment_type": cg,
                "group_type": "optional",
                "is_active": True,
                "sorting_order": 0,
            },
        )
        self.stdout.write(f"  {'+' if created else '~'} AccessorySlot {slot.code}")

    def _seed_rules(self):
        dv = EquipmentType.objects.filter(code="directional-valve").first()
        lsb = EquipmentType.objects.filter(code="lsb").first()
        cg = EquipmentType.objects.filter(code="cable-gland").first()
        ftp = EquipmentType.objects.filter(code="fitting-thread-pipe").first()

        # lsb.cable_gland_thread_id → cable-gland.thread_id
        if lsb and cg:
            DerivationRule.objects.update_or_create(
                code="lsb-cable-gland-thread",
                defaults={
                    "source_type": lsb,
                    "source_scope": "product",
                    "source_product_field": "cable_gland_thread_id",
                    "target_type": cg,
                    "target_param": "thread_id",
                    "transform_mode": "copy",
                    "transform_config": None,
                    "priority": 10,
                    "is_active": True,
                },
            )
            self.stdout.write("  ~ DerivationRule lsb-cable-gland-thread")

        # global.temp_min ≤ -40 → fitting-thread-pipe.pipe_material_id = нерж
        if ftp:
            DerivationRule.objects.update_or_create(
                code="global->fitting-thread-pipe:pipe_material_cold",
                defaults={
                    "source_type": None,
                    "source_scope": "global",
                    "source_product_field": "",
                    "target_type": ftp,
                    "target_param": "pipe_material_id",
                    "transform_mode": "switch",
                    "transform_config": [
                        {
                            "condition": {"field": "global.temp_min", "operator": "lte", "value": -40},
                            "value": "4",
                        }
                    ],
                    "priority": 0,
                    "is_active": True,
                },
            )
            self.stdout.write("  ~ DerivationRule global->fitting-thread-pipe:pipe_material_cold")

    def _seed_recommendations(self):
        for source_code, target_code, title, text in RECOMMENDATIONS:
            source = EquipmentType.objects.filter(code=source_code).first() if source_code else None
            target = EquipmentType.objects.filter(code=target_code).first()
            if target is None:
                self.stdout.write(self.style.WARNING(f"  skip {source_code}->{target_code}: target not found"))
                continue
            rec, created = SelectionRecommendation.objects.update_or_create(
                source_type=source,
                target_type=target,
                defaults={"title": title, "text": text, "is_active": True},
            )
            self.stdout.write(f"  {'+' if created else '~'} {rec}")

        self.stdout.write(self.style.SUCCESS("Done."))
