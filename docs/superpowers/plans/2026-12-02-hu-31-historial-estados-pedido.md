# Plan de Implementación: HU-31 Historial Completo de Cambios de Estado del Pedido (Solo Backend)

**Goal:** Completar y validar en el backend la consulta cronológica e inalterable del historial de cambios de estado de un pedido (`status_history` en `GET /api/v1/orders/<order_number>` y el endpoint dedicado `GET /api/v1/orders/<order_number>/history`), incluyendo estado inicial al crearse el pedido, registro de transiciones manuales y automáticas, fecha/hora de cada registro y orden determinista ante cambios casi simultáneos.

**Architecture:**
- Reutilización del modelo `OrderStatusHistory` (`db_table = "order_status_history"`, `ordering = ["created_at", "id"]`) y del servicio único `change_order_status` / `create_order_from_cart` en `apps/orders/services.py` (sin migraciones nuevas).
- Nuevo selector `list_order_status_history(*, user: User, order_number: str)` en `apps/orders/selectors.py` que valida pertenencia (`user=user`) y retorna el historial ordenado cronológicamente por `("created_at", "id")`.
- Enriquecimiento retrocompatible de `OrderStatusHistorySerializer` en `apps/orders/serializers.py` exponiendo `id`, `from_status`, `from_status_label`, `to_status`, `to_status_label`, `is_automatic`, `note` y `created_at` (todos de solo lectura).
- Nueva vista de solo lectura `OrderHistoryView(APIView)` en `apps/orders/views.py` (`GET /api/v1/orders/<str:order_number>/history` y con `/` final) protegida con `IsCustomer`, devolviendo `404 not_found` para pedidos ajenos o inexistentes, `405 method_not_allowed` ante escrituras (inalterabilidad) y cabecera `Cache-Control: no-store`.
- Ejecución paralela: implementación de selector/serializador/vista/ruta delegada a subagente mientras **Gemini 4 Argon (`--thinking-level high`)** genera las pruebas unitarias y de aceptación.

**Tech Stack:** Django 5.2 LTS, Django REST Framework 3.16, PostgreSQL 17 (verificado localmente con SQLite en memoria), uv, pytest-django, freezegun, ruff, drf-spectacular.

**Spec:** HU-31 en `RMSHOP/docs/backlog.md`, `RMSHOP/docs/arquitectura.md` (secciones 4.1, 4.2, 5.3, 5.5).

## Global Constraints

- Alcance exclusivo de backend (`apps/backend`); retrocompatible con `OrderResultPage.tsx` en `apps/frontend/src/features/orders/`.
- Inalterabilidad por el cliente: el cliente solo tiene acceso de lectura (`GET`); cualquier intento de mutación (`POST`, `PUT`, `PATCH`, `DELETE`) se rechaza con `405 method_not_allowed`.
- Cada registro incluye estado destino legible (`to_status`, `to_status_label`), fecha y hora (`created_at`), origen automático/manual (`is_automatic`) y nota.
- Todos los cambios (manuales con `changed_by` y automáticos con `changed_by=None`) quedan registrados cronológicamente por `("created_at", "id")`.
- Aislamiento estricto: un cliente nunca accede al historial de otro cliente (`404 not_found`).

## Review Focus

1. **AC-HU-31-1 (Camino feliz):** Pedido con 3 cambios posteriores (4 registros contando creación o 3 transiciones) muestra todos con fecha y hora en orden cronológico ascendente tanto en detalle como en `/history`.
2. **AC-HU-31-2 (Alternativo/Error):** Pedido recién creado (`create_order_from_cart`) muestra al menos su estado inicial (`pending_payment` / `"Pendiente de Pago"`) con `created_at`.
3. **AC-HU-31-3 (Caso límite):** Dos cambios casi simultáneos (mismo instante `created_at` o milisegundos de diferencia) conservan orden coherente y determinista por `("created_at", "id")`.
4. **RNF Inalterabilidad y Seguridad:** El cliente no puede crear, modificar ni eliminar registros del historial (`405`), peticiones sin sesión retornan `401` y pedidos ajenos retornan `404`.

---

### Tarea 1 (Paralela - Stream A): Selector, Serializador, Vista y Rutas de Historial

**Archivos:**
- Modificar: `RMSHOP/apps/backend/apps/orders/selectors.py`
- Modificar: `RMSHOP/apps/backend/apps/orders/serializers.py`
- Modificar: `RMSHOP/apps/backend/apps/orders/views.py`
- Modificar: `RMSHOP/apps/backend/apps/orders/urls.py`

- [x] **Paso 1.1: Agregar `list_order_status_history` en `selectors.py`**
- [x] **Paso 1.2: Enriquecer `OrderStatusHistorySerializer` con `id`, `from_status_label` e `is_automatic` de solo lectura**
- [x] **Paso 1.3: Implementar `OrderHistoryView` en `views.py` y rutas `orders/<str:order_number>/history` en `urls.py`**
- [x] **Paso 1.4: Validar `ruff check`, `ruff format --check` y `manage.py check`**

---

### Tarea 2 (Paralela - Stream B): Generación de Pruebas con Gemini 4 Argon (`--thinking-level high`)

**Archivos:**
- Modificar: `RMSHOP/apps/backend/apps/orders/tests/test_selectors.py`
- Crear: `RMSHOP/apps/backend/apps/orders/tests/test_hu31_acceptance.py`

- [x] **Paso 2.1: Compilar prompt de HU-31 con contexto real del proyecto**
- [x] **Paso 2.2: Invocar `call_argon.py --thinking-level high`**
- [x] **Paso 2.3: Integrar pruebas generadas y formatear con `ruff format`**

---

### Tarea 3: Verificación Global y Cierre Documental

**Archivos:**
- Modificar: `RMSHOP/docs/backlog.md`
- Modificar: `.agents/skills/index-proyecto/SKILL.md`
- Modificar: `RMSHOP/docs/superpowers/plans/2026-12-02-hu-31-historial-estados-pedido.md`

- [x] **Paso 3.1: Ejecutar `.\.venv\Scripts\pytest.exe apps/orders/ apps/payments/tests/test_payment_results.py -v` (`DATABASE_URL=sqlite:///:memory:`) -> 94 passed in 8.26s**
- [x] **Paso 3.2: Ejecutar `makemigrations --check --dry-run`, `ruff check apps/orders` y `ruff format --check apps/orders` -> No changes detected / All checks passed / 18 files already formatted**
- [x] **Paso 3.3: Marcar HU-31 `[BACKEND LISTO]` en `docs/backlog.md`, actualizar `index-proyecto` y cerrar checklist del plan**
- [ ] **Paso 3.4 (Pendiente en entorno Docker): Ejecutar `docker compose run --rm backend pytest` y `migrate` contra PostgreSQL 17 cuando Docker Desktop esté activo**
