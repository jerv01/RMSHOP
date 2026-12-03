# Plan de Implementación: HU-29 Lista de Pedidos del Cliente (Solo Backend)

**Goal:** Consolidar e implementar en el backend la consulta de "Mis pedidos" para el cliente autenticado (`GET /api/v1/orders`) sobre el modelo y contrato de `origin/develop`, retornando sus pedidos propios ordenados del más reciente al más antiguo con fecha, total y estado, sin pérdida en listas largas y con aislamiento estricto de datos (0 fugas entre clientes).

**Architecture:**
- Integrado sobre `origin/develop` (`e995d29`), que ya define `apps.orders.models.Order`, `OrderItem`, `OrderStatusHistory`, `OrderStatus` (los 7 estados oficiales) y `OrderListSerializer` (arreglo JSON `[{order_number, status, status_label, total, created_at}]` consumido por `OrdersListPage.tsx` en frontend).
- Nuevo módulo `apps/orders/selectors.py` con `list_customer_orders(*, user: User)` filtrando estrictamente por `user=user` y ordenando determinísticamente por `("-created_at", "-id")` usando el índice `idx_orders_user_created`.
- `OrderListView` en `apps/orders/views.py` protegida con `IsCustomer`, devolviendo la lista completa ordenada (`[]` cuando el cliente no tiene pedidos para que el frontend muestre `"Aún no tienes pedidos"`) y cabecera `Cache-Control: no-store`.
- Pruebas unitarias y de aceptación generadas con **Gemini 4 Argon (`--thinking-level high`)** y adaptadas al esquema real de `origin/develop`.

**Tech Stack:** Django 5.2 LTS, Django REST Framework 3.16, PostgreSQL 17 (verificado localmente con SQLite en memoria), uv, pytest-django, freezegun, ruff, drf-spectacular.

**Spec:** HU-29 en `RMSHOP/docs/backlog.md`, `RMSHOP/docs/arquitectura.md` (secciones 4.1, 4.2, 5.1–5.3).

## Global Constraints

- Alcance exclusivo de backend (`apps/backend`); se preserva el contrato de arreglo JSON (`OrderSummary[]`) esperado por `apps/frontend/src/features/orders/OrdersListPage.tsx`.
- Aislamiento estricto: un cliente nunca ve pedidos de otro (0 fugas), ignorando cualquier query param externo (`user`, `user_id`, etc.) y filtrando exclusivamente por `request.user`.
- Ordenamiento determinista del más reciente al más antiguo (`-created_at`, `-id`).
- Precios y totales en COP sin decimales (`DecimalField(max_digits=12, decimal_places=0)`).
- Rendimiento: carga en `<= 3s` con consulta O(1) (`1` query SQL sobre índice `(user, -created_at)`, sin N+1).

## Review Focus

1. **AC-HU-29-1 (Camino feliz):** Cliente autenticado con pedidos consulta `GET /api/v1/orders` y recibe `order_number`, `created_at`, `total`, `status` y `status_label` ordenados del más reciente al más antiguo.
2. **AC-HU-29-2 (Alternativo/Error):** Cliente sin pedidos recibe `[]` (HTTP 200) para mostrar `"Aún no tienes pedidos"`.
3. **AC-HU-29-3 (Caso límite):** Cliente con muchos pedidos (45+) recibe todos los pedidos sin pérdida ni duplicados.
4. **RNF Seguridad y Rendimiento:** Petición sin sesión devuelve `401 not_authenticated`, token inválido `401 authentication_failed`, 0 fugas entre clientes o administradores consultando `/api/v1/orders`, y 50 pedidos cargados en `1` query SQL en `< 3s`.

---

### Tarea 1: Selector y Vista de Listado sobre `origin/develop`

**Archivos:**
- Crear: `RMSHOP/apps/backend/apps/orders/selectors.py`
- Modificar: `RMSHOP/apps/backend/apps/orders/views.py`

- [x] **Paso 1.1: Integrar `origin/develop` (`e995d29`) en `feat/pedido_cliente` manteniendo compatibilidad con `Order`, `OrderListSerializer` y `apps.payments`**
- [x] **Paso 1.2: Implementar `list_customer_orders(*, user)` en `apps/orders/selectors.py` con orden determinista `("-created_at", "-id")`**
- [x] **Paso 1.3: Actualizar `OrderListView.get` en `apps/orders/views.py` para usar `list_customer_orders` y cabecera `Cache-Control: no-store`**

---

### Tarea 2: Pruebas con Gemini 4 Argon (`--thinking-level high`)

**Archivos:**
- Crear: `RMSHOP/apps/backend/apps/orders/tests/test_selectors.py`
- Crear: `RMSHOP/apps/backend/apps/orders/tests/test_hu29_acceptance.py`

- [x] **Paso 2.1: Generar suite con `call_argon.py --thinking-level high` y adaptarla al esquema real de `Order` y `OrderListSerializer` en `origin/develop`**

---

### Tarea 3: Verificación y Cierre Documental

**Archivos:**
- Modificar: `RMSHOP/docs/backlog.md`
- Modificar: `.agents/skills/index-proyecto/SKILL.md`
- Modificar: `RMSHOP/docs/superpowers/plans/2026-12-02-hu-29-lista-pedidos-cliente.md`

- [x] **Paso 3.1: Ejecutar `.\.venv\Scripts\pytest.exe apps/orders/ -v` (`DATABASE_URL=sqlite:///:memory:`) -> 58 passed (incluye `test_services.py`, `test_views.py`, `test_selectors.py`, `test_hu29_acceptance.py` y `test_hu30_acceptance.py`)**
- [x] **Paso 3.2: Ejecutar `manage.py makemigrations --check --dry-run`, `ruff check apps/orders` y `ruff format --check apps/orders`**
- [x] **Paso 3.3: Marcar HU-29 como `[BACKEND LISTO]` en `RMSHOP/docs/backlog.md` y actualizar `.agents/skills/index-proyecto/SKILL.md`**
- [ ] **Paso 3.4 (Pendiente en entorno Docker): Ejecutar `docker compose run --rm backend pytest` y `migrate` contra PostgreSQL 17 cuando Docker Desktop esté activo**
