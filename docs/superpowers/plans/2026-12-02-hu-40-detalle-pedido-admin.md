# Plan de Implementación — HU-40: Consultar el detalle de un pedido para Administrador

> **Estado:** Completado (Backend) — verificado en `apps/orders` (127 passed)  
> **Rama:** `feat/pedidos_administrador`  
> **Alcance:** Exclusivamente Backend (`RMSHOP/apps/backend`), sin frontend.  
> **Ejecución paralela:** Stream A (Subagente `self` implementa selector, serializer, vista y rutas) + Stream B (`Gemini 4 Argon --thinking-level high` genera la suite de pruebas).

---

## 1. Requisitos y Criterios de Aceptación (HU-40)

- **Actor:** Administrador (`IsRMAdmin`, `request.auth.role == "admin"`).
- **Endpoint:** `GET /api/v1/admin/orders/<order_number>` (y con `/` final).
- **Tareas funcionales:**
  - Mostrar productos con variante y cantidad (`OrderItem` individuales: `id`, `variant_id`, `product_name`, `color`, `size`, `unit_price`, `quantity`, `subtotal`).
  - Mostrar dirección de entrega (`municipality`, `address_line`, `recipient_name`, `phone`).
  - Mostrar datos de contacto del cliente (`customer`: `id`, `email`, `first_name`, `last_name`, `full_name`).
  - Mostrar totales (`subtotal`, `shipping_cost`, `total`), estado actual (`status`, `status_label`), timestamps (`payment_expires_at`, `created_at`, `updated_at`) e historial cronológico (`status_history`).
- **Restricciones:**
  - Carga en `<= 3s` con consultas SQL acotadas (`select_related("user")` + `prefetch_related` de `items` y `status_history`).
  - Datos personales visibles únicamente para administradores (`401` sin autenticar, `403 permission_denied` para cliente normal).
  - Respuesta con `Cache-Control: no-store`.
- **Criterios de Aceptación:**
  - `AC-HU-40-1`: Dado un pedido, el administrador ve productos, dirección, cliente, totales, estado e historial.
  - `AC-HU-40-2`: Dado un pedido inexistente, retorna `404` con mensaje `"Pedido no encontrado"`.
  - `AC-HU-40-3`: Dado un pedido con varias variantes del mismo diseño, cada variante aparece por separado con su cantidad.

---

## 2. Tareas

- [x] **Stream A — Implementación Backend (`apps/orders`)**:
  - `selectors.py`: extraer helper compartido `_order_detail_prefetches()` y agregar `get_admin_order_by_number(*, order_number: str) -> Order`.
  - `serializers.py`: agregar `AdminOrderDetailSerializer` reutilizando `AdminOrderCustomerSerializer`, `OrderItemSerializer` y `OrderStatusHistorySerializer`.
  - `views.py`: agregar `OrderNotFound(ApiError)` (`404`, `"Pedido no encontrado"`) y `AdminOrderDetailView` (`IsRMAdmin`, `Cache-Control: no-store`).
  - `urls.py`: registrar `admin/orders/<str:order_number>` y `admin/orders/<str:order_number>/`.
- [x] **Stream B — Pruebas con Argon (`--thinking-level high`)**:
  - Generar pruebas de selector (`TestGetAdminOrderSelector` en `apps/orders/tests/test_selectors.py`) y aceptación (`apps/orders/tests/test_hu40_acceptance.py`) cubriendo AC-HU-40-1/2/3, RBAC (`401`/`403`), historial cronológico y límite de queries SQL.
- [x] **Integración y Verificación**:
  - Ejecutar `ruff format`, `ruff check`, `makemigrations --check --dry-run` y `pytest apps/orders/ -v`.
- [x] **Documentación**:
  - Marcar `HU-40` como `[BACKEND LISTO]` en `RMSHOP/docs/backlog.md`.
  - Actualizar `.agents/skills/index-proyecto/SKILL.md`.
