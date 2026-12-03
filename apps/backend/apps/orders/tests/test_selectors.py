from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone
from freezegun import freeze_time

from apps.orders.models import Order, OrderStatus, OrderStatusHistory
from apps.orders.selectors import (
    get_customer_order_by_number,
    list_customer_orders,
    list_order_status_history,
)
from apps.orders.services import change_order_status
from apps.users.models import User

BOGOTA_TZ = ZoneInfo("America/Bogota")


def _make_order(
    *,
    user: User,
    order_number: str,
    status: str = OrderStatus.PENDING_PAYMENT,
    subtotal: Decimal = Decimal("100000"),
    shipping_cost: Decimal = Decimal("5000"),
    total: Decimal = Decimal("105000"),
) -> Order:
    return Order.objects.create(
        user=user,
        order_number=order_number,
        status=status,
        subtotal=subtotal,
        shipping_cost=shipping_cost,
        total=total,
        municipality="Cali",
        address_line="Calle 5 # 10-20",
        recipient_name="Valeria Gómez",
        phone="3001234567",
        payment_expires_at=timezone.now() + timedelta(minutes=30),
    )


@pytest.fixture
def customer_a() -> User:
    return User.objects.create(
        clerk_user_id="user_selector_customer_a",
        email="customer.a@rmshop.co",
        first_name="Valeria",
        last_name="Gómez",
    )


@pytest.fixture
def customer_b() -> User:
    return User.objects.create(
        clerk_user_id="user_selector_customer_b",
        email="customer.b@rmshop.co",
        first_name="Mateo",
        last_name="Ríos",
    )


@pytest.mark.django_db
class TestListCustomerOrdersSelector:
    def test_returns_empty_queryset_when_customer_has_no_orders(
        self,
        customer_a: User,
        customer_b: User,
    ) -> None:
        _make_order(
            user=customer_b,
            order_number="RM-9001",
            status=OrderStatus.PAYMENT_APPROVED,
            subtotal=Decimal("120000"),
            shipping_cost=Decimal("10000"),
            total=Decimal("130000"),
        )

        qs = list_customer_orders(user=customer_a)

        assert qs.count() == 0
        assert list(qs) == []

    def test_filters_strictly_by_user_with_zero_cross_customer_leaks(
        self,
        customer_a: User,
        customer_b: User,
    ) -> None:
        order_a1 = _make_order(
            user=customer_a,
            order_number="RM-0101",
            status=OrderStatus.PENDING_PAYMENT,
            total=Decimal("80000"),
        )
        order_a2 = _make_order(
            user=customer_a,
            order_number="RM-0102",
            status=OrderStatus.SHIPPED,
            total=Decimal("195000"),
        )
        _make_order(
            user=customer_b,
            order_number="RM-0201",
            status=OrderStatus.DELIVERED,
            total=Decimal("310000"),
        )

        result_a = list(list_customer_orders(user=customer_a))
        result_b = list(list_customer_orders(user=customer_b))

        assert {order.id for order in result_a} == {order_a1.id, order_a2.id}
        assert all(order.user_id == customer_a.id for order in result_a)
        assert len(result_b) == 1
        assert result_b[0].order_number == "RM-0201"

    def test_orders_are_sorted_from_newest_to_oldest_by_created_at(
        self,
        customer_a: User,
    ) -> None:
        with freeze_time("2026-10-01 09:00:00-05:00"):
            oldest = _make_order(
                user=customer_a,
                order_number="RM-0001",
                status=OrderStatus.DELIVERED,
                total=Decimal("90000"),
            )
        with freeze_time("2026-11-15 14:30:00-05:00"):
            middle = _make_order(
                user=customer_a,
                order_number="RM-0002",
                status=OrderStatus.SHIPPED,
                total=Decimal("140000"),
            )
        with freeze_time("2026-12-20 18:45:00-05:00"):
            newest = _make_order(
                user=customer_a,
                order_number="RM-0003",
                status=OrderStatus.IN_PREPARATION,
                total=Decimal("220000"),
            )

        orders = list(list_customer_orders(user=customer_a))

        assert [o.id for o in orders] == [newest.id, middle.id, oldest.id]

    def test_tie_breaker_orders_by_descending_id_when_created_at_is_identical(
        self,
        customer_a: User,
    ) -> None:
        same_timestamp = datetime(2026, 12, 1, 10, 0, 0, tzinfo=BOGOTA_TZ)
        with freeze_time(same_timestamp):
            first_created = _make_order(
                user=customer_a,
                order_number="RM-0010",
                status=OrderStatus.PAYMENT_APPROVED,
                total=Decimal("100000"),
            )
            second_created = _make_order(
                user=customer_a,
                order_number="RM-0011",
                status=OrderStatus.PAYMENT_APPROVED,
                total=Decimal("110000"),
            )

        orders = list(list_customer_orders(user=customer_a))

        assert [o.id for o in orders] == [second_created.id, first_created.id]

    def test_includes_all_seven_order_statuses(
        self,
        customer_a: User,
    ) -> None:
        all_statuses = [choice[0] for choice in OrderStatus.choices]
        for idx, status_code in enumerate(all_statuses, start=1):
            _make_order(
                user=customer_a,
                order_number=f"RM-700{idx}",
                status=status_code,
                total=Decimal(str(idx * 50000)),
            )

        returned_statuses = [o.status for o in list_customer_orders(user=customer_a)]

        assert len(returned_statuses) == 7
        assert set(returned_statuses) == set(all_statuses)

    def test_requires_keyword_only_user_argument(
        self,
        customer_a: User,
    ) -> None:
        with pytest.raises(TypeError):
            list_customer_orders(customer_a)  # type: ignore[misc]


@pytest.mark.django_db
class TestGetCustomerOrderSelector:
    """Pruebas unitarias para el selector get_customer_order_by_number (HU-30)."""

    def test_returns_order_belonging_to_authenticated_customer(
        self,
        customer_a: User,
    ) -> None:
        created_order = _make_order(
            user=customer_a,
            order_number="RM-3001",
            status=OrderStatus.SHIPPED,
            subtotal=Decimal("120000"),
            shipping_cost=Decimal("10000"),
            total=Decimal("130000"),
        )

        fetched_order = get_customer_order_by_number(
            user=customer_a,
            order_number="RM-3001",
        )

        assert fetched_order.pk == created_order.pk
        assert fetched_order.order_number == "RM-3001"
        assert fetched_order.status == OrderStatus.SHIPPED
        assert fetched_order.get_status_display() == "Enviado"

    def test_raises_does_not_exist_when_order_belongs_to_another_user(
        self,
        customer_a: User,
        customer_b: User,
    ) -> None:
        _make_order(
            user=customer_b,
            order_number="RM-3002",
            status=OrderStatus.IN_PREPARATION,
            subtotal=Decimal("80000"),
            shipping_cost=Decimal("5000"),
            total=Decimal("85000"),
        )

        with pytest.raises(Order.DoesNotExist):
            get_customer_order_by_number(user=customer_a, order_number="RM-3002")

    def test_raises_does_not_exist_when_order_number_is_unknown(
        self,
        customer_a: User,
    ) -> None:
        with pytest.raises(Order.DoesNotExist):
            get_customer_order_by_number(user=customer_a, order_number="RM-9999")

    def test_enforces_keyword_only_arguments(
        self,
        customer_a: User,
    ) -> None:
        with pytest.raises(TypeError):
            get_customer_order_by_number(customer_a, "RM-3001")  # type: ignore[misc]

    def test_executes_bounded_queries_with_prefetch(
        self,
        customer_a: User,
        django_assert_num_queries,
    ) -> None:
        _make_order(
            user=customer_a,
            order_number="RM-3003",
            status=OrderStatus.DELIVERED,
            subtotal=Decimal("50000"),
            shipping_cost=Decimal("5000"),
            total=Decimal("55000"),
        )

        with django_assert_num_queries(3):
            order = get_customer_order_by_number(user=customer_a, order_number="RM-3003")
            assert order.status == OrderStatus.DELIVERED
            list(order.items.all())
            list(order.status_history.all())


@pytest.mark.django_db
class TestListOrderStatusHistorySelector:
    """Pruebas unitarias del selector list_order_status_history (HU-31)."""

    def _create_order_with_initial_history(
        self,
        *,
        user: User,
        order_number: str = "ORD-20260401-0100",
    ) -> Order:
        order = _make_order(
            user=user,
            order_number=order_number,
            status=OrderStatus.PENDING_PAYMENT,
            subtotal=Decimal("50000"),
            shipping_cost=Decimal("5000"),
            total=Decimal("55000"),
        )
        OrderStatusHistory.objects.create(
            order=order,
            from_status="",
            to_status=OrderStatus.PENDING_PAYMENT,
            changed_by=user,
            note="Pedido creado al iniciar el pago.",
        )
        return order

    def test_returns_chronological_history_for_owner(self):
        user = User.objects.create(
            clerk_user_id="user_sel_hu31_owner",
            email="sel_hu31_owner@example.com",
        )
        admin = User.objects.create(
            clerk_user_id="user_sel_hu31_admin",
            email="sel_hu31_admin@example.com",
        )
        order = self._create_order_with_initial_history(user=user)

        change_order_status(
            order=order,
            to_status=OrderStatus.PAYMENT_APPROVED,
            changed_by=None,
            note="Pago confirmado por pasarela.",
        )
        change_order_status(
            order=order,
            to_status=OrderStatus.IN_PREPARATION,
            changed_by=admin,
            note="Empacando en bodega.",
        )
        change_order_status(
            order=order,
            to_status=OrderStatus.SHIPPED,
            changed_by=admin,
            note="Despachado con transportadora.",
        )

        history = list(list_order_status_history(user=user, order_number=order.order_number))

        assert len(history) == 4
        assert [item.from_status for item in history] == [
            "",
            OrderStatus.PENDING_PAYMENT,
            OrderStatus.PAYMENT_APPROVED,
            OrderStatus.IN_PREPARATION,
        ]
        assert [item.to_status for item in history] == [
            OrderStatus.PENDING_PAYMENT,
            OrderStatus.PAYMENT_APPROVED,
            OrderStatus.IN_PREPARATION,
            OrderStatus.SHIPPED,
        ]
        assert [item.changed_by_id for item in history] == [
            user.id,
            None,
            admin.id,
            admin.id,
        ]

    def test_tie_breaking_by_id_when_created_at_is_identical(self):
        user = User.objects.create(
            clerk_user_id="user_sel_hu31_tie",
            email="sel_hu31_tie@example.com",
        )
        order = self._create_order_with_initial_history(
            user=user,
            order_number="ORD-20260401-0101",
        )
        change_order_status(
            order=order,
            to_status=OrderStatus.PAYMENT_REJECTED,
            changed_by=None,
            note="Intento de pago rechazado.",
        )
        change_order_status(
            order=order,
            to_status=OrderStatus.CANCELLED,
            changed_by=None,
            note="Cancelación automática por rechazo.",
        )

        same_timestamp = timezone.now()
        OrderStatusHistory.objects.filter(order=order).update(created_at=same_timestamp)

        history = list(list_order_status_history(user=user, order_number=order.order_number))

        assert [item.to_status for item in history] == [
            OrderStatus.PENDING_PAYMENT,
            OrderStatus.PAYMENT_REJECTED,
            OrderStatus.CANCELLED,
        ]
        assert history[0].id < history[1].id < history[2].id

    def test_raises_does_not_exist_for_other_customers_order(self):
        owner = User.objects.create(
            clerk_user_id="user_sel_hu31_owner2",
            email="sel_hu31_owner2@example.com",
        )
        intruder = User.objects.create(
            clerk_user_id="user_sel_hu31_intruder",
            email="sel_hu31_intruder@example.com",
        )
        order = self._create_order_with_initial_history(
            user=owner,
            order_number="ORD-20260401-0102",
        )

        with pytest.raises(Order.DoesNotExist):
            list_order_status_history(
                user=intruder,
                order_number=order.order_number,
            )

    def test_raises_does_not_exist_for_unknown_order_number(self):
        user = User.objects.create(
            clerk_user_id="user_sel_hu31_unknown",
            email="sel_hu31_unknown@example.com",
        )

        with pytest.raises(Order.DoesNotExist):
            list_order_status_history(
                user=user,
                order_number="ORD-99999999-9999",
            )

    def test_requires_keyword_only_arguments(self):
        user = User.objects.create(
            clerk_user_id="user_sel_hu31_kw",
            email="sel_hu31_kw@example.com",
        )

        with pytest.raises(TypeError):
            list_order_status_history(user, "ORD-20260401-0103")  # type: ignore[misc]

    def test_executes_in_two_queries(self, django_assert_num_queries):
        user = User.objects.create(
            clerk_user_id="user_sel_hu31_perf",
            email="sel_hu31_perf@example.com",
        )
        order = self._create_order_with_initial_history(
            user=user,
            order_number="ORD-20260401-0104",
        )
        change_order_status(
            order=order,
            to_status=OrderStatus.PAYMENT_APPROVED,
            changed_by=None,
        )

        with django_assert_num_queries(2):
            entries = list(
                list_order_status_history(
                    user=user,
                    order_number=order.order_number,
                )
            )
            assert len(entries) == 2
