# Plan de Implementación: HU-32 Cancelar Pedido Antes de Pagarlo (Solo Backend)

**Goal:** Implementar en el backend la cancelación voluntaria de un pedido por el cliente antes del pago (`POST /api/v1/orders/<order_number>/cancel`) y exponer `can_cancel` en el detalle del pedido (`OrderSerializer`), liberando el stock retenido exactamente una vez, registrando el cambio en `OrderStatusHistory` y garantizando resolución coherente si un pago se aprueba de forma concurrente.

**Architecture:**
- Nueva excepción de dominio `OrderNotCancellable(ApiError)` (`status_code = 409`, `default_code = "order_not_cancellable"`) y servicio atómico `cancel_customer_order(*, user: User, order_number: str, note: str = "")` en `apps/orders/services.py` con bloqueo `select_for_update(of=("self",))` sobre `Order`.
- En `apps/orders/serializers.py`: campo `can_cancel` (`obj.status == OrderStatus.PENDING_PAYMENT`) en `OrderSerializer` (`AC-HU-32-2`) y serializador `OrderCancelInputSerializer` (`confirmed` por defecto `True`, rechazando `False` con `400 validation_error`, y `note` opcional).
- Nueva vista `OrderCancelView(APIView)` en `apps/orders/views.py` (`POST /api/v1/orders/<str:order_number>/cancel` y con `/` final) protegida con `IsCustomer`, devolviendo `200 OK` con `OrderSerializer` actualizado y `Cache-Control: no-store`, `404 not_found` ante pedidos ajenos o inexistentes, y `409 order_not_cancellable` si el pago ya fue aprobado.
- Ejecución paralela: implementación de servicio/serializador/vista/ruta delegada a subagente mientras **Gemini 4 Argon (`--thinking-level high`)** genera las pruebas de aceptación.

**Tech Stack:** Django 5.2 LTS, Django REST Framework 3.16, PostgreSQL 17 (verificado localmente con SQLite en memoria), uv, pytest-django, ruff, drf-spectacular.

**Spec:** HU-32 en `RMSHOP/docs/backlog.md`, `RMSHOP/docs/arquitectura.md` (secciones 4.2, 5.3, 5.5).

## Global Constraints

- Alcance exclusivo de backend (`apps/backend`); retrocompatible con `OrderDetail` y `OrderListPage` en `apps/frontend/src/features/orders/`.
- Cancelación permitida para el cliente únicamente en estado `pending_payment` (`can_cancel = True`); en `payment_approved`, `in_preparation`, `shipped` o `delivered` retorna `can_cancel = False` y `POST .../cancel` responde `409 order_not_cancellable` informando postventa por WhatsApp.
- Idempotencia y atomicidad: cancelar dos veces un pedido ya `cancelled` devuelve `200 OK` sin reintegrar stock por segunda vez (`StockMovement` único).
- Colisión pago aprobado vs cancelación (`AC-HU-32-3`): ambos flujos serializan sobre el bloqueo de fila de `Order`; prevalece exactamente un resultado coherente (`PAYMENT_APPROVED` con `409` al cancelar, o `CANCELLED` con `Payment.needs_review=True` sin reactivar el pedido).
- Rendimiento: reflejado en `<= 3s`.

## Review Focus

1. **AC-HU-32-1 (Camino feliz):** Pedido `"Pendiente de Pago"` confirmado para cancelar pasa a `"cancelled"` (`"Cancelado"`), `can_cancel=False`, registra entrada en `OrderStatusHistory` con `changed_by=customer` y devuelve el stock una sola vez.
2. **AC-HU-32-2 (Alternativo/Error):** Pedido en `"Pago aprobado"` (y estados posteriores) expone `can_cancel=False` en detalle y rechaza `POST .../cancel` con `409 order_not_cancellable` sin modificar estado ni stock.
3. **AC-HU-32-3 (Caso límite):** Colisión entre aprobación de pago (`apply_mp_order`/`approve_order_payment`) y cancelación del cliente resuelve un único estado final coherente y lo informa claramente.
4. **RNF Confirmación, Seguridad y Rendimiento:** `confirmed=false` retorna `400 validation_error`, `401` sin sesión, `404` para pedido ajeno sin mutarlo, y respuesta en `< 3s`.

---

### Tarea 1 (Paralela - Stream A): Servicio, Serializadores, Vista y Rutas de Cancelación

**Archivos:**
- Modificar: `RMSHOP/apps/backend/apps/orders/services.py`
- Modificar: `RMSHOP/apps/backend/apps/orders/serializers.py`
- Modificar: `RMSHOP/apps/backend/apps/orders/views.py`
- Modificar: `RMSHOP/apps/backend/apps/orders/urls.py`

- [x] **Paso 1.1: Agregar `OrderNotCancellable` y `cancel_customer_order` en `services.py`**
- [x] **Paso 1.2: Agregar `can_cancel` a `OrderSerializer` y crear `OrderCancelInputSerializer` en `serializers.py`**
- [x] **Paso 1.3: Implementar `OrderCancelView` en `views.py` y rutas `orders/<str:order_number>/cancel` en `urls.py`**
- [x] **Paso 1.4: Validar `ruff check`, `ruff format --check` y `manage.py check`**

---

### Tarea 2 (Paralela - Stream B): Generación de Pruebas con Gemini 4 Argon (`--thinking-level high`)

**Archivos:**
- Crear: `RMSHOP/apps/backend/apps/orders/tests/test_hu32_acceptance.py`

- [x] **Paso 2.1: Compilar prompt de HU-32 con contexto real del proyecto**
- [x] **Paso 2.2: Invocar `call_argon.py --thinking-level high`**
- [x] **Paso 2.3: Integrar pruebas generadas y formatear con `ruff format`**

---

### Tarea 3: Verificación Global y Cierre Documental

**Archivos:**
- Modificar: `RMSHOP/docs/backlog.md`
- Modificar: `.agents/skills/index-proyecto/SKILL.md`
- Modificar: `RMSHOP/docs/superpowers/plans/2026-12-02-hu-32-cancelar-pedido-cliente.md`

- [x] **Paso 3.1: Ejecutar `.\.venv\Scripts\pytest.exe apps/orders/ apps/payments/tests/test_payment_results.py -v` (`DATABASE_URL=sqlite:///:memory:`) -> 102 passed in 7.91s**
- [x] **Paso 3.2: Ejecutar `makemigrations --check --dry-run`, `ruff check apps/orders` y `ruff format --check apps/orders` -> No changes detected / All checks passed / 19 files already formatted**
- [x] **Paso 3.3: Marcar HU-32 `[BACKEND LISTO]` en `docs/backlog.md`, actualizar `index-proyecto` y cerrar checklist del plan**
- [ ] **Paso 3.4 (Pendiente en entorno Docker): Ejecutar `docker compose run --rm backend pytest` y `migrate` contra PostgreSQL 17 cuando Docker Desktop esté activo**
