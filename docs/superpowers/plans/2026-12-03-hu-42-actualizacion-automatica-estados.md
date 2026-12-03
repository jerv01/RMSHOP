# Plan de Implementación — HU-42: Actualización automática de estados por eventos del sistema

> **Estado:** Completado (Backend) — verificado en `apps/orders/` + `test_payment_results.py` (188 passed)  
> **Rama:** `feat/pedidos_administrador`  
> **Alcance:** Exclusivamente Backend (`RMSHOP/apps/backend`), sin frontend.  
> **Ejecución paralela:** Stream A (Subagente `self` ajusta `orders` y `payments`) + Stream B (`Gemini 4 Argon --thinking-level high` genera la suite de aceptación HU-42).

---

## 1. Hallazgos de Auditoría y Brechas Cubiertas

Los eventos base (HU-22, HU-23, HU-24 y HU-32) ya existen en `apps/orders/services.py` y `apps/payments/services.py`, pero al contrastar contra HU-42 se detectaron tres brechas concretas:
1. **Origen `"Sistema"` explícito en historial de administrador:** `OrderStatusHistorySerializer` solo exponía `is_automatic`. Se agrega `AdminOrderStatusHistorySerializer` (subclase exclusiva para `AdminOrderDetailSerializer`) con `origin` (`"Sistema"` cuando `changed_by_id is None`, `"Cliente"` si corresponde al dueño del pedido, `"Administrador"` en otro caso) y `.select_related("order")` en el prefetch para mantener 0 queries adicionales.
2. **Eventos duplicados cuando el pedido ya avanzó en bodega:** En `apply_mp_order`, si un webhook duplicado `OUTCOME_APPROVED` llegaba después de que el administrador pasó el pedido a `IN_PREPARATION`/`SHIPPED`/`DELIVERED`, se marcaba `needs_review=True` por error. Se trata como idempotente sin bandera de error.
3. **Eventos contradictorios tras pago aprobado (`AC-HU-42-3`):** Si llegaba `OUTCOME_REJECTED` para un pedido ya en estado post-pago (`PAYMENT_APPROVED`, `IN_PREPARATION`, `SHIPPED`, `DELIVERED`), `apply_mp_order` sobrescribía `payment.status = REJECTED` y `reject_order_payment` lo ignoraba en silencio. Ahora no altera `order.status` ni degrada `payment.status = APPROVED`, marca `payment.needs_review = True` y registra `logger.warning` estructurado.

---

## 2. Tareas

- [x] **Stream A — Ajustes Backend (`apps/orders` y `apps/payments`)**:
  - `apps/orders/selectors.py`: incluir `.select_related("order")` en el `Prefetch` de `status_history` dentro de `_order_detail_prefetches()`.
  - `apps/orders/serializers.py`: agregar `AdminOrderStatusHistorySerializer` con campo `origin` (`"Sistema"` / `"Cliente"` / `"Administrador"`) y usarlo en `AdminOrderDetailSerializer`.
  - `apps/payments/services.py`: endurecer `apply_mp_order` para idempotencia post-pago y registro (`needs_review=True` + `logger.warning`) de eventos contradictorios sin aplicar cambios al pedido.
- [x] **Stream B — Pruebas con Argon (`--thinking-level high`)**:
  - Crear `apps/orders/tests/test_hu42_acceptance.py` verificando AC-HU-42-1, AC-HU-42-2, AC-HU-42-3, los 4 flujos (HU-22/23/24/32), `origin == "Sistema"`, visibilidad en panel admin sin intervención y tiempo `< 30s`.
- [x] **Integración y Verificación**:
  - Ejecutar `ruff format`, `ruff check`, `makemigrations --check --dry-run` y `pytest apps/orders/ apps/payments/tests/test_payment_results.py -v`.
- [x] **Documentación**:
  - Marcar `HU-42` como `[BACKEND LISTO]` en `RMSHOP/docs/backlog.md`.
  - Actualizar `.agents/skills/index-proyecto/SKILL.md`.
