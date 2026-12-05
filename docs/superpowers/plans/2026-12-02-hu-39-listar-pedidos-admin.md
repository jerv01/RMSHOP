# Plan de Implementación: HU-39 Listar Todos los Pedidos para Administrador (Solo Backend)

**Goal:** Implementar en el backend el listado administrativo de todos los pedidos de la tienda (`GET /api/v1/admin/orders`), mostrando cliente (nombre y correo), fecha, total y estado actual, con soporte de filtrado por cualquiera de los 7 estados oficiales, paginación sin pérdida, mensaje `"No hay pedidos"` cuando no hay resultados y restricción estricta por rol `IsRMAdmin`.

**Architecture:**
- Selector `list_admin_orders(*, status_filter: str | None = None) -> QuerySet[Order]` en `apps/orders/selectors.py` usando `select_related("user")` (evita N+1 al serializar datos del cliente), ordenando por `("-created_at", "-id")` y validando `status_filter` contra `OrderStatus.values` (si es inválido lanza `ValidationError`).
- Serializadores `AdminOrderCustomerSerializer`, `AdminOrderListSerializer` y `AdminOrderListResponseSerializer` en `apps/orders/serializers.py` exponiendo `order_number`, `customer` (`id`, `email`, `first_name`, `last_name`, `full_name`), `created_at`, `total`, `status` y `status_label`.
- Paginación `AdminOrderPagination(PageNumberPagination)` (`page_size = 20`, `page_size_query_param = "page_size"`, `max_page_size = 100`) y vista `AdminOrderListView(APIView)` en `apps/orders/views.py` protegida con `IsRMAdmin`, retornando `"message": "No hay pedidos"` cuando `count == 0` y cabecera `Cache-Control: no-store`.
- Rutas `admin/orders` y `admin/orders/` en `apps/orders/urls.py`.
- Ejecución paralela: implementación de selector/serializadores/vista/rutas delegada a subagente mientras **Gemini 4 Argon (`--thinking-level high`)** genera las pruebas unitarias y de aceptación.

**Tech Stack:** Django 5.2 LTS, Django REST Framework 3.16, PostgreSQL 17, uv, pytest-django, freezegun, ruff, drf-spectacular.

**Spec:** HU-39 en `RMSHOP/docs/backlog.md`, `RMSHOP/docs/arquitectura.md` (secciones 4.1, 4.2, 5.3).

## Global Constraints

- Alcance exclusivo de backend (`apps/backend`); el frontend de `admin/orders/OrdersPage.tsx` sigue en construcción.
- Acceso exclusivo para administradores (`IsRMAdmin`): visitantes sin sesión reciben `401 not_authenticated` y clientes registrados sin rol `admin` reciben `403 permission_denied`.
- Los 7 estados oficiales soportados en listado y filtro `?status=`: `pending_payment`, `payment_approved`, `payment_rejected`, `in_preparation`, `shipped`, `delivered`, `cancelled`.
- Cero N+1 queries mediante `select_related("user")` (`2` queries SQL: `COUNT` + `SELECT ... JOIN users`) y carga en `<= 3s`.

## Review Focus

1. **AC-HU-39-1 (Camino feliz):** Administrador ve pedidos de múltiples clientes con cliente, fecha, total, estado y etiqueta legible, y puede filtrar por `?status=`.
2. **AC-HU-39-2 (Alternativo/Error):** Sin pedidos (o filtro sin coincidencias) retorna `count: 0`, `results: []` y `message: "No hay pedidos"`.
3. **AC-HU-39-3 (Caso límite):** Listas extensas (45+ pedidos) se paginan sin pérdida ni duplicados (`page_size=20`, configurable hasta `max_page_size=100`).
4. **RNF Seguridad y Rendimiento:** Solo administradores acceden (`403` clientes, `401` anónimos), filtro inválido retorna `400 validation_error`, y 50 pedidos cargan en `2` queries SQL y `< 3s`.

---

### Tarea 1 (Paralela - Stream A): Selector, Serializadores, Vista y Rutas Admin

**Archivos:**
- Modificar: `RMSHOP/apps/backend/apps/orders/selectors.py`
- Modificar: `RMSHOP/apps/backend/apps/orders/serializers.py`
- Modificar: `RMSHOP/apps/backend/apps/orders/views.py`
- Modificar: `RMSHOP/apps/backend/apps/orders/urls.py`

- [x] **Paso 1.1: Implementar `list_admin_orders` en `selectors.py`**
- [x] **Paso 1.2: Implementar `AdminOrderCustomerSerializer`, `AdminOrderListSerializer` y `AdminOrderListResponseSerializer` en `serializers.py`**
- [x] **Paso 1.3: Implementar `AdminOrderPagination` y `AdminOrderListView` en `views.py` y rutas `admin/orders` en `urls.py`**
- [x] **Paso 1.4: Validar `ruff check`, `ruff format --check` y `manage.py check`**

---

### Tarea 2 (Paralela - Stream B): Generación de Pruebas con Gemini 4 Argon (`--thinking-level high`)

**Archivos:**
- Modificar: `RMSHOP/apps/backend/apps/orders/tests/test_selectors.py`
- Crear: `RMSHOP/apps/backend/apps/orders/tests/test_hu39_acceptance.py`

- [x] **Paso 2.1: Compilar prompt de HU-39 con contexto real del proyecto**
- [x] **Paso 2.2: Invocar `call_argon.py --thinking-level high`**
- [x] **Paso 2.3: Integrar pruebas generadas y formatear con `ruff format`**

---

### Tarea 3: Verificación Global y Cierre Documental

**Archivos:**
- Modificar: `RMSHOP/docs/backlog.md`
- Modificar: `.agents/skills/index-proyecto/SKILL.md`
- Modificar: `RMSHOP/docs/superpowers/plans/2026-12-02-hu-39-listar-pedidos-admin.md`

- [x] **Paso 3.1: Ejecutar `pytest apps/orders/ -v` en Docker PostgreSQL 17 -> 116 passed in 14.41s (+ re-verificación de `test_hu39_acceptance.py` tras formateo)**
- [x] **Paso 3.2: Ejecutar `makemigrations --check --dry-run`, `ruff check .` y `ruff format --check .` -> No changes detected / All checks passed / 160 files already formatted**
- [x] **Paso 3.3: Marcar HU-39 `[BACKEND LISTO]` en `docs/backlog.md`, actualizar `index-proyecto` y cerrar checklist del plan**
