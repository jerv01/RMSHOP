from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from freezegun import freeze_time

from apps.catalog.models import Category, Product, ProductVariant
from apps.orders.models import Order, OrderItem, OrderStatus, OrderStatusHistory
from apps.orders.selectors import (
    get_admin_order_by_number,
    get_customer_order_by_number,
    list_admin_orders,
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


@pytest.mark.django_db
class TestListAdminOrdersSelector:
    """Pruebas unitarias del selector list_admin_orders (HU-39)."""

    def test_lists_all_orders_from_multiple_customers_ordered_by_newest_first(self):
        user_a = User.objects.create(
            clerk_user_id="user_hu39_sel_a",
            email="a@rmshop.co",
            first_name="Ana",
            last_name="Pérez",
        )
        user_b = User.objects.create(
            clerk_user_id="user_hu39_sel_b",
            email="b@rmshop.co",
            first_name="Bruno",
            last_name="Díaz",
        )

        older = _make_order(
            user=user_a,
            order_number="RM-3901",
            status=OrderStatus.PENDING_PAYMENT,
        )
        newer = _make_order(
            user=user_b,
            order_number="RM-3902",
            status=OrderStatus.SHIPPED,
        )
        base_time = timezone.now()
        Order.objects.filter(pk=older.pk).update(created_at=base_time - timedelta(hours=2))
        Order.objects.filter(pk=newer.pk).update(created_at=base_time - timedelta(hours=1))

        result = list(list_admin_orders())

        assert [order.order_number for order in result] == ["RM-3902", "RM-3901"]

    def test_filters_orders_by_valid_status_and_strips_whitespace(self):
        user = User.objects.create(
            clerk_user_id="user_hu39_sel_filter",
            email="filter@rmshop.co",
        )
        _make_order(
            user=user,
            order_number="RM-3903",
            status=OrderStatus.PENDING_PAYMENT,
        )
        shipped = _make_order(
            user=user,
            order_number="RM-3904",
            status=OrderStatus.SHIPPED,
        )

        result = list(list_admin_orders(status_filter="  shipped  "))

        assert [order.id for order in result] == [shipped.id]

    def test_raises_validation_error_on_invalid_status_filter(self):
        with pytest.raises(ValidationError) as exc_info:
            list_admin_orders(status_filter="unknown_status")

        assert exc_info.value.message_dict == {"status": ["Estado de pedido no válido."]}

    def test_preloads_user_with_select_related_in_single_query(
        self,
        django_assert_num_queries,
    ):
        for idx in range(3):
            user = User.objects.create(
                clerk_user_id=f"user_hu39_sel_q_{idx}",
                email=f"q{idx}@rmshop.co",
                first_name=f"Nombre{idx}",
            )
            _make_order(
                user=user,
                order_number=f"RM-391{idx}",
            )

        with django_assert_num_queries(1):
            orders = list(list_admin_orders())
            emails = [order.user.email for order in orders]

        assert len(emails) == 3

    def test_requires_keyword_only_arguments(self):
        with pytest.raises(TypeError):
            list_admin_orders("shipped")  # type: ignore[misc]


@pytest.mark.django_db
class TestGetAdminOrderSelector:
    def test_returns_order_from_any_customer_with_prefetched_relations(
        self,
        django_assert_num_queries: Any,
    ) -> None:
        customer = User.objects.create(
            clerk_user_id="user_hu40_sel_cust",
            email="hu40.selector@example.com",
            first_name="Laura",
            last_name="Gómez",
        )
        admin = User.objects.create(
            clerk_user_id="user_hu40_sel_admin",
            email="admin.hu40@example.com",
            first_name="Admin",
            last_name="RM",
        )
        category = Category.objects.create(name="Camisetas HU40", slug="camisetas-hu40-sel")
        product = Product.objects.create(
            category=category,
            name="Camiseta Oversize RM",
            slug="camiseta-oversize-rm-hu40-sel",
            description="Algodón peruano",
            price=Decimal("85000.00"),
            material="Algodón",
        )
        variant_m = ProductVariant.objects.create(
            product=product,
            color="Negro",
            size="M",
            stock_quantity=10,
        )
        variant_l = ProductVariant.objects.create(
            product=product,
            color="Negro",
            size="L",
            stock_quantity=8,
        )

        order = Order.objects.create(
            user=customer,
            order_number="RM-HU40-SEL-0001",
            status=OrderStatus.IN_PREPARATION,
            subtotal=Decimal("255000.00"),
            shipping_cost=Decimal("12000.00"),
            total=Decimal("267000.00"),
            municipality="Medellín",
            address_line="Calle 10 # 43A-30 Apto 502",
            recipient_name="Laura Gómez",
            phone="3001234567",
            payment_expires_at=timezone.now() + timedelta(minutes=15),
        )
        item_first = OrderItem.objects.create(
            order=order,
            variant=variant_m,
            product_name=product.name,
            color=variant_m.color,
            size=variant_m.size,
            unit_price=Decimal("85000.00"),
            quantity=2,
            subtotal=Decimal("170000.00"),
        )
        item_second = OrderItem.objects.create(
            order=order,
            variant=variant_l,
            product_name=product.name,
            color=variant_l.color,
            size=variant_l.size,
            unit_price=Decimal("85000.00"),
            quantity=1,
            subtotal=Decimal("85000.00"),
        )

        h1 = OrderStatusHistory.objects.create(
            order=order,
            from_status="",
            to_status=OrderStatus.PENDING_PAYMENT,
            changed_by=customer,
            note="Pedido creado",
        )
        h2 = OrderStatusHistory.objects.create(
            order=order,
            from_status=OrderStatus.PENDING_PAYMENT,
            to_status=OrderStatus.PAYMENT_APPROVED,
            changed_by=None,
            note="Pago aprobado automáticamente por pasarela",
        )
        h3 = OrderStatusHistory.objects.create(
            order=order,
            from_status=OrderStatus.PAYMENT_APPROVED,
            to_status=OrderStatus.IN_PREPARATION,
            changed_by=admin,
            note="En preparación por equipo de operaciones",
        )

        with django_assert_num_queries(3):
            fetched = get_admin_order_by_number(order_number=order.order_number)

        with django_assert_num_queries(0):
            customer_email = fetched.user.email
            fetched_items = list(fetched.items.all())
            fetched_history = list(fetched.status_history.all())

        assert fetched.id == order.id
        assert customer_email == "hu40.selector@example.com"
        assert [item.id for item in fetched_items] == [item_first.id, item_second.id]
        assert [entry.id for entry in fetched_history] == [h1.id, h2.id, h3.id]

    def test_raises_does_not_exist_when_order_number_not_found(self) -> None:
        with pytest.raises(Order.DoesNotExist):
            get_admin_order_by_number(order_number="RM-INEXISTENTE-9999")
