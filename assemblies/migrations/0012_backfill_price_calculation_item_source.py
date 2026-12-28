from django.db import migrations


def backfill_legacy_items(apps, schema_editor):
    """Заполнить base_price/base_currency/price_source у старых строк калькуляции.

    До появления «Калькуляции цены» у строки хранилась только справочная
    цена из БД в рублях (`base_price_rub`). После миграции 0011 у таких строк
    `base_price` = NULL, `base_currency` = NULL, `price_source` = 'manual'.
    Восстанавливаем происхождение: цена из БД в RUB.
    """
    PriceCalculationItem = apps.get_model('assemblies', 'PriceCalculationItem')
    Currency = apps.get_model('price', 'Currency')

    rub = Currency.objects.filter(code='RUB').first()
    qs = PriceCalculationItem.objects.filter(
        base_price__isnull=True,
        base_price_rub__isnull=False,
    )
    for item in qs.iterator():
        item.base_price = item.base_price_rub
        item.base_currency_id = rub.id if rub is not None else None
        item.price_source = 'db'
        item.save(update_fields=['base_price', 'base_currency', 'price_source'])


class Migration(migrations.Migration):

    dependencies = [
        ('assemblies', '0011_price_calculation_document'),
        ('price', '0016_complex_price_item_unique'),
    ]

    operations = [
        migrations.RunPython(backfill_legacy_items, migrations.RunPython.noop),
    ]
