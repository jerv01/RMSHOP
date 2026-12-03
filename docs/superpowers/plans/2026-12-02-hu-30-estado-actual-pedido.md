# Plan de Implementación: HU-30 Ver Estado Actual del Pedido (Solo Backend)

**Goal:** Consolidar y verificar en el backend la consulta de detalle de un pedido del cliente autenticado (`GET /api/v1/orders/<order_number>`) sobre `origin/develop`, exponiendo el estado actual con código y etiqueta en español (los 7 estados oficiales), garantizando 0 discrepancias entre base de datos, lista y detalle, recarga fresca sin caché (`Cache-Control: no-store`) y denegación de acceso ante pedidos de otros clientes.

**Architecture:**
- Integrado sobre `origin/develop` (`e995d29`), reutilizando `Order`, `OrderItem`, `OrderStatusHistory`, `OrderStatus` y `OrderSerializer`.
- Selectores en `apps/orders/selectors.py` (`get_customer_orders_with_details` con `Prefetch` de `items` y `status_history`, y `get_customer_order_by_number(*, user, order_number)`).
- Vista `OrderDetailView` en `apps/orders/views.py` (manteniendo `get_customer_order(user, order_number)` compatible con `apps.payments.views`) protegida con `IsCustomer`, retornando `404 not_found` cuando el pedido no existe o pertenece a otro cliente y `Cache-Control: no-store` en detalle y listado (`AC-HU-30-3`).
- Pruebas unitarias y de aceptación generadas con **Gemini 4 Argon (`--thinking-level high`)** y adaptadas al esquema real de `origin/develop`.

**Tech Stack:** Django 5.2 LTS, Django REST Framework 3.16, PostgreSQL 17 (verificado localmente con SQLite en memoria), uv, pytest-django, ruff, drf-spectacular.

**Spec:** HU-30 en `RMSHOP/docs/backlog.md`, `RMSHOP/docs/arquitectura.md` (secciones 4.1, 4.2, 5.3).

## Global Constraints

- Alcance exclusivo de backend (`apps/backend`); compatibilidad total con `OrderDetail` y `OrderSummary` en `apps/frontend/src/features/orders/`.
- Los 7 estados oficiales: `pending_payment` ("Pendiente de Pago"), `payment_approved` ("Pago aprobado"), `payment_rejected` ("Pago rechazado"), `in_preparation` ("En preparación"), `shipped` ("Enviado"), `delivered` ("Entregado"), `cancelled` ("Cancelado").
- Estado visible con texto (`status_label`) en lista (`HU-29`) y detalle (`HU-30`), con 0 discrepancias respecto al estado registrado en BD.
- Aislamiento estricto: un pedido de otro cliente retorna `404 not_found` sin filtrar su existencia ni contenido.
- Sin caché HTTP (`Cache-Control: no-store`) para que cambios de estado recientes se reflejen inmediatamente al recargar.

## Review Focus

1. **AC-HU-30-1 (Camino feliz):** Pedido en estado `"shipped"` retorna `"status": "shipped"` y `"status_label": "Enviado"` en lista y detalle; lo mismo para los 7 estados.
2. **AC-HU-30-2 (Alternativo/Error):** Pedido que pertenece a otro cliente (o no existe) retorna `404` (`code="not_found"`) sin exponer datos.
3. **AC-HU-30-3 (Caso límite):** Cambio de estado reciente en BD se refleja de inmediato al volver a consultar `GET /api/v1/orders/<order_number>` y `GET /api/v1/orders`, con `Cache-Control: no-store`.
4. **RNF Consistencia y Seguridad:** `401 not_authenticated` sin sesión, 0 discrepancias entre `Order.status` / `get_status_display()` y JSON en lista + detalle, consulta O(1) (`3` queries SQL en detalle con `prefetch_related`).

---

### Tarea 1: Selectores y Cabeceras `no-store` sobre `origin/develop`

**Archivos:**
- Modificar: `RMSHOP/apps/backend/apps/orders/selectors.py`
- Modificar: `RMSHOP/apps/backend/apps/orders/views.py`

- [x] **Paso 1.1: Implementar `get_customer_orders_with_details` y `get_customer_order_by_number` en `selectors.py`**
- [x] **Paso 1.2: Conectar `OrderDetailView` y `customer_orders` en `views.py` con `selectors.py` y `Cache-Control: no-store`**

---

### Tarea 2: Pruebas con Gemini 4 Argon (`--thinking-level high`)

**Archivos:**
- Modificar: `RMSHOP/apps/backend/apps/orders/tests/test_selectors.py`
- Crear: `RMSHOP/apps/backend/apps/orders/tests/test_hu30_acceptance.py`

- [x] **Paso 2.1: Generar pruebas con `call_argon.py --thinking-level high` y adaptarlas al esquema real de `OrderSerializer` en `origin/develop`**

---

### Tarea 3: Verificación Global y Cierre Documental

**Archivos:**
- Modificar: `RMSHOP/docs/backlog.md`
- Modificar: `.agents/skills/index-proyecto/SKILL.md`
- Modificar: `RMSHOP/docs/superpowers/plans/2026-12-02-hu-30-estado-actual-pedido.md`

- [x] **Paso 3.1: Ejecutar `.\.venv\Scripts\pytest.exe apps/orders/ -v` (`DATABASE_URL=sqlite:///:memory:`) -> 58 passed**
- [x] **Paso 3.2: Ejecutar `manage.py makemigrations --check --dry-run`, `ruff check apps/orders` y `ruff format --check apps/orders` -> No changes detected / All checks passed / 17 files already formatted**
- [x] **Paso 3.3: Marcar HU-30 `[BACKEND LISTO]` en `docs/backlog.md`, actualizar `index-proyecto` y cerrar checklist del plan**
- [ ] **Paso 3.4 (Pendiente en entorno Docker): Ejecutar `docker compose run --rm backend pytest` y `migrate` contra PostgreSQL 17 cuando Docker Desktop esté activo**
