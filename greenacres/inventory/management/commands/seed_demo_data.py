import os
import random
import uuid
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from delivery.models import LogisticsLane
from inventory.models import Shed, TruckLoad
from leadtime.models import Manufacturer
from lot.models import LotZone
from stores.models import Store

# Roughly bounds middle Georgia, where Green Acres stores/vendors sit.
GEORGIA_LAT_RANGE = (32.6, 34.9)
GEORGIA_LON_RANGE = (-85.5, -82.5)


class Command(BaseCommand):
    help = (
        "Populate stores, manufacturers, lot zones, logistics lanes, truck "
        "loads, and sheds with Faker-generated data for local sandboxing. "
        "Additive only - never deletes existing data. Refuses to run unless "
        "ALLOW_DEMO_DATA_SEED=true is set in the environment, so this can "
        "never fire against a real environment by accident."
    )

    def add_arguments(self, parser):
        parser.add_argument("--stores", type=int, default=3)
        parser.add_argument("--manufacturers", type=int, default=4)
        parser.add_argument("--lot-zones", type=int, default=4)
        parser.add_argument("--loads", type=int, default=8)
        parser.add_argument(
            "--sheds-per-load",
            type=int,
            default=4,
            help="Max sheds generated per load; actual count per load is randomized up to this.",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=None,
            help="Random seed, for reproducible output across runs.",
        )
        parser.add_argument(
            "--yes",
            action="store_true",
            help="Required. Confirms you intend to write fake data to this database.",
        )

    def handle(self, *args, **options):
        if os.environ.get("ALLOW_DEMO_DATA_SEED", "").strip().lower() not in {
            "1",
            "true",
            "yes",
        }:
            raise CommandError(
                "Refusing to run: set ALLOW_DEMO_DATA_SEED=true in the environment "
                "running this command. This is a hard guard against ever seeding "
                "fake data into a real environment by accident."
            )
        if not options["yes"]:
            raise CommandError(
                "Pass --yes to confirm you want to write fake data to this database."
            )

        from faker import Faker

        faker = Faker()
        seed = options["seed"]
        if seed is not None:
            Faker.seed(seed)
            random.seed(seed)

        demo_tag = uuid.uuid4().hex[:6]

        with transaction.atomic():
            stores = self._seed_stores(faker, options["stores"], demo_tag)
            manufacturers = self._seed_manufacturers(
                faker, options["manufacturers"], demo_tag
            )
            lot_zones = self._seed_lot_zones(faker, options["lot_zones"], demo_tag)
            lanes = self._seed_lanes(manufacturers, stores)
            loads = self._seed_loads(faker, options["loads"], lanes)
            sheds = self._seed_sheds(
                faker,
                loads,
                stores,
                manufacturers,
                lot_zones,
                options["sheds_per_load"],
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded (tag {demo_tag}): {len(stores)} stores, "
                f"{len(manufacturers)} manufacturers, {len(lot_zones)} lot zones, "
                f"{len(lanes)} logistics lanes, {len(loads)} truck loads, "
                f"{len(sheds)} sheds."
            )
        )

    # -- helpers --------------------------------------------------------

    def _georgia_latlng(self):
        lat = round(random.uniform(*GEORGIA_LAT_RANGE), 6)
        lon = round(random.uniform(*GEORGIA_LON_RANGE), 6)
        return lat, lon

    def _seed_stores(self, faker, count, demo_tag):
        stores = []
        for _ in range(count):
            city = faker.unique.city()
            name = f"{city} (Demo {demo_tag})"
            lat, lon = self._georgia_latlng()
            stores.append(
                Store.objects.create(
                    name=name,
                    code=slugify(name)[:20],
                    stock_shed_target=random.randint(5, 30),
                    active=True,
                    street_address=faker.street_address(),
                    city=city,
                    state="GA",
                    postal_code=faker.postcode(),
                    latitude=lat,
                    longitude=lon,
                )
            )
        return stores

    def _seed_manufacturers(self, faker, count, demo_tag):
        manufacturers = []
        for _ in range(count):
            company = faker.unique.company()
            code = f"{demo_tag[:3]}{faker.unique.random_number(digits=3, fix_len=True)}".upper()[
                :10
            ]
            lat, lon = self._georgia_latlng()
            manufacturers.append(
                Manufacturer.objects.create(
                    name=f"{company} (Demo)",
                    code=code,
                    description=faker.catch_phrase(),
                    street_address=faker.street_address(),
                    city=faker.city(),
                    state="GA",
                    postal_code=faker.postcode(),
                    latitude=lat,
                    longitude=lon,
                    active=True,
                )
            )
        return manufacturers

    def _seed_lot_zones(self, faker, count, demo_tag):
        zones = []
        for i in range(count):
            zones.append(
                LotZone.objects.create(
                    name=f"{faker.unique.word().capitalize()} Zone ({demo_tag} {i + 1})",
                    description=faker.sentence(),
                    sort_order=i,
                    is_active=True,
                )
            )
        return zones

    def _seed_lanes(self, manufacturers, stores):
        lanes = []
        if not manufacturers or not stores:
            return lanes
        for i, manufacturer in enumerate(manufacturers):
            store = stores[i % len(stores)]
            lanes.append(
                LogisticsLane.objects.create(
                    label=f"{manufacturer.name} -> {store.name}",
                    start_location_key=f"manufacturer:{manufacturer.pk}",
                    end_location_key=f"store:{store.pk}",
                    sequence=i,
                    active=True,
                )
            )
        return lanes

    def _seed_loads(self, faker, count, lanes):
        loads = []
        year = timezone.now().year
        existing_max = (
            TruckLoad.objects.filter(year=year)
            .order_by("-load_number")
            .values_list("load_number", flat=True)
            .first()
            or 0
        )
        for offset in range(1, count + 1):
            order_date = faker.date_between(start_date="-90d", end_date="-30d")
            pickup_date = order_date + timedelta(days=random.randint(3, 14))
            received_date = None
            if random.random() > 0.3:
                received_date = pickup_date + timedelta(days=random.randint(0, 5))
            loads.append(
                TruckLoad.objects.create(
                    year=year,
                    load_number=existing_max + offset,
                    ordered=True,
                    order_date=order_date,
                    pickup_date=pickup_date,
                    received_date=received_date,
                    notes=faker.sentence(),
                    current_lane=random.choice(lanes) if lanes else None,
                )
            )
        return loads

    def _seed_sheds(
        self, faker, loads, stores, manufacturers, lot_zones, max_per_load
    ):
        sheds = []
        for load in loads:
            for _ in range(random.randint(1, max(1, max_per_load))):
                if load.received_date:
                    status = random.choices(
                        [Shed.Status.INVENTORY, Shed.Status.SOLD],
                        weights=[70, 30],
                    )[0]
                else:
                    status = Shed.Status.ORDERED

                siding_painted = random.choice([True, False])
                lot_zone = (
                    random.choice(lot_zones)
                    if status == Shed.Status.INVENTORY and lot_zones
                    else None
                )
                sheds.append(
                    Shed.objects.create(
                        customer_code=(
                            faker.bothify("CUST-####")
                            if status == Shed.Status.SOLD
                            else None
                        ),
                        width=random.choice(Shed.Width.values),
                        length=random.choice(Shed.Length.values),
                        style=random.choice(Shed.Style.values),
                        siding_painted=siding_painted,
                        lp_smart_siding=not siding_painted,
                        siding_color=random.choice(Shed.Color.values),
                        trim_color=random.choice(Shed.Color.values),
                        roofing_color=random.choice(Shed.RoofingColor.values),
                        door_location=random.choice(Shed.DoorLocation.values),
                        status=status,
                        load=load,
                        manufacturer=(
                            random.choice(manufacturers) if manufacturers else None
                        ),
                        notes=faker.sentence() if random.random() < 0.3 else "",
                        order_date=load.order_date,
                        pickup_date=load.pickup_date,
                        store=random.choice(stores) if stores else None,
                        current_lot_zone=lot_zone,
                    )
                )
        return sheds
