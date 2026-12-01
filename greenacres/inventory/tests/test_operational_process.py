from datetime import date, timedelta

from django.contrib.auth.models import AnonymousUser, User
from django.test import RequestFactory, TestCase
from django.urls import reverse

from greenacres.context_processors import operational_process
from inventory.models import Shed, TruckLoad
from inventory.services.operational_process import build_operational_process_stages


class OperationalProcessProviderTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def _request(self, path="/", user=None):
        request = self.factory.get(path)
        request.user = user or User.objects.create_user(username="strip-user")
        request.resolver_match = None
        return request

    def _shed(self, serial, status, load=None):
        return Shed.objects.create(
            serial=serial,
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status=status,
            load=load,
        )

    def _stages_by_key(self):
        request = self._request()
        stages = build_operational_process_stages(request, today=date(2026, 7, 18))
        return {stage["key"]: stage for stage in stages}

    def test_stage_provider_counts_lifecycle_statuses_and_load_work(self):
        scheduled_load = TruckLoad.objects.create(
            year=2026,
            load_number=1,
            pickup_date=date(2026, 7, 20),
        )
        TruckLoad.objects.create(year=2026, load_number=2)

        self._shed("LS260001", Shed.Status.WISH_LIST)
        self._shed("LS260002", Shed.Status.TO_ORDER)
        self._shed("LS260003", Shed.Status.ORDERED, load=scheduled_load)
        self._shed("LS260004", Shed.Status.ORDERED)
        self._shed("LS260005", Shed.Status.INVENTORY)
        self._shed("LS260006", Shed.Status.SOLD)

        stages = self._stages_by_key()

        self.assertEqual(stages["wishlist"]["count"], 1)
        self.assertEqual(stages["to_order"]["count"], 1)
        self.assertEqual(stages["ordered"]["count"], 2)
        self.assertEqual(stages["loads"]["count"], 1)
        self.assertEqual(stages["load_planning"]["count"], 3)
        self.assertEqual(stages["inventory"]["count"], 1)
        self.assertEqual(stages["sold"]["count"], 1)

    def test_health_states_reflect_overdue_loads_and_planning_blocks(self):
        today = date(2026, 7, 18)
        TruckLoad.objects.create(
            year=2026,
            load_number=1,
            pickup_date=today - timedelta(days=1),
        )
        TruckLoad.objects.create(year=2026, load_number=2)
        self._shed("LS260010", Shed.Status.TO_ORDER)

        stages = self._stages_by_key()

        self.assertEqual(stages["loads"]["health"], "attention")
        self.assertEqual(stages["loads"]["exception_count"], 1)
        self.assertEqual(stages["load_planning"]["health"], "blocking")
        self.assertEqual(stages["load_planning"]["exception_count"], 2)

    def test_normal_health_when_no_exceptions_exist(self):
        TruckLoad.objects.create(
            year=2026,
            load_number=1,
            pickup_date=date(2026, 7, 20),
        )

        stages = self._stages_by_key()

        self.assertEqual(stages["loads"]["health"], "normal")
        self.assertEqual(stages["loads"]["exception_count"], 0)
        self.assertEqual(stages["load_planning"]["health"], "normal")
        self.assertEqual(stages["load_planning"]["exception_count"], 0)

    def test_context_processor_skips_anonymous_users_without_queries(self):
        request = self._request(user=AnonymousUser())

        with self.assertNumQueries(0):
            context = operational_process(request)

        self.assertEqual(context, {})


class OperationalProcessRenderingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="strip-render")
        self.client.force_login(self.user)

    def _shed(self, serial, status):
        return Shed.objects.create(
            serial=serial,
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status=status,
        )

    def test_authenticated_pages_render_process_strip_and_stage_links(self):
        self._shed("LS260020", Shed.Status.WISH_LIST)

        response = self.client.get(reverse("home"))

        self.assertContains(response, "operational-process-strip")
        self.assertContains(response, 'href="/inventory/wishlist#wishlist-stage"')
        self.assertContains(response, 'href="/inventory/wishlist#to-order-stage"')
        self.assertContains(response, 'href="/inventory/wishlist#ordered-stage"')
        self.assertContains(response, 'href="/delivery/loads/contents/"')
        self.assertContains(response, 'href="/delivery/dashboard/"')
        self.assertContains(response, 'href="/inventory/"')
        self.assertContains(response, 'href="/inventory/sold_sheds"')

    def test_wishlist_page_exposes_process_stage_anchors(self):
        response = self.client.get(reverse("wishlist"))

        self.assertContains(response, 'id="ordered-stage"')
        self.assertContains(response, 'id="to-order-stage"')
        self.assertContains(response, 'id="wishlist-stage"')

    def test_anonymous_rendered_login_page_does_not_render_process_strip(self):
        self.client.logout()

        response = self.client.get(reverse("home"), follow=True)

        self.assertNotContains(response, "operational-process-strip")
