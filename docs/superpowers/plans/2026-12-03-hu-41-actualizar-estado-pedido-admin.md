# Plan de Implementación — HU-41: Actualizar estado del pedido (Administrador)

> **Estado:** Completado (Backend) — verificado en `apps/orders` + `test_payment_results.py` (179 passed)  
> **Rama:** `feat/pedidos_administrador`  
> **Alcance:** Exclusivamente Backend (`RMSHOP/apps/backend`), sin frontend.  
> **Ejecución paralela:** Stream A (Subagente `self` implementa servicio, serializador, vista y rutas) + Stream B (`Gemini 4 Argon --thinking-level high` genera pruebas unitarias y de aceptación).

---

## 1. Requisitos y Criterios de Aceptación (HU-41)

- **Actor:** Administrador (`IsRMAdmin`, `request.auth.role == "admin"`).
- **Endpoint:** `PATCH /api/v1/admin/orders/<order_number>/status` (y con `/` final).
- **Reglas de negocio y transiciones:**
  - Solo estados manuales permitidos: `in_preparation` ("En preparación"), `shipped` ("Enviado"), `delivered` ("Entregado").
  - Progresión secuencial permitida (reutilizando `ALLOWED_TRANSITIONS` en `apps/orders/services.py`):
    - `payment_approved` -> `in_preparation`
    - `in_preparation` -> `shipped`
    - `shipped` -> `delivered`
  - Se rechaza cualquier otro estado destino (ej. `pending_payment`, `payment_approved`, `cancelled`), saltos/retrocesos o cambios sobre pedidos `pending_payment`, `payment_rejected`, `cancelled` o `delivered`.
  - Registra `OrderStatusHistory` con `changed_by = admin_user`, `created_at` y `note`.
  - Dispara señal `order_status_changed` vía `transaction.on_commit(...)` con `send_robust` como punto de enganche desacoplado para notificaciones (HU-48).
- **Restricciones:**
  - Cambio visible inmediatamente para el cliente en `< 5s` (`GET /api/v1/orders` y `GET /api/v1/orders/<order_number>` con `Cache-Control: no-store`).
  - Solo administradores pueden actualizar estados (`401` sin auth/token inválido, `403` para clientes).
- **Criterios de aceptación:**
  - `AC-HU-41-1`: Dado un pedido en `payment_approved`, el admin lo pasa a `in_preparation` y el cliente ve `"En preparación"`.
  - `AC-HU-41-2`: Dado un pedido `pending_payment` o `cancelled`, intentar pasarlo a `shipped` es rechazado (`400`, `invalid_status_transition`).
  - `AC-HU-41-3`: Dado un pedido `delivered`, intentar cambiarlo se bloquea (`400`, `invalid_status_transition`).

---

## 2. Tareas

- [x] **Stream A — Implementación Backend (`apps/orders`)**:
  - `services.py`: definir `MANUAL_ADMIN_STATUSES`, señal `order_status_changed` emitida en `transaction.on_commit` desde `change_order_status`, y servicio `@transaction.atomic` `update_admin_order_status(*, order_number, admin_user, to_status, note="")`.
  - `serializers.py`: agregar `AdminOrderStatusUpdateInputSerializer` (`status` restringido a `MANUAL_ADMIN_STATUSES`, `note` opcional `max_length=255`).
  - `views.py`: agregar `AdminOrderStatusUpdateView` (`PATCH`, `IsRMAdmin`, `OrderNotFound` 404, respuesta `AdminOrderDetailSerializer` `200 OK` con `Cache-Control: no-store`).
  - `urls.py`: registrar `admin/orders/<str:order_number>/status` y `admin/orders/<str:order_number>/status/`.
- [x] **Stream B — Pruebas con Argon (`--thinking-level high`)**:
  - Pruebas unitarias de servicio en `apps/orders/tests/test_services.py` y pruebas de aceptación/seguridad/rendimiento en `apps/orders/tests/test_hu41_acceptance.py`.
- [x] **Integración y Verificación**:
  - Ejecutar `ruff format`, `ruff check`, `makemigrations --check --dry-run` y `pytest apps/orders/ -v`.
- [x] **Documentación**:
  - Marcar `HU-41` como `[BACKEND LISTO]` en `RMSHOP/docs/backlog.md`.
  - Actualizar `.agents/skills/index-proyecto/SKILL.md`.
