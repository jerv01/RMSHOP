# Plan de Implementación: HU-46 a HU-49, correos transaccionales de pedidos

**Goal:** El cliente recibe un correo cuando su pedido:
- se crea (HU-46);
- recibe el resultado del pago (HU-47);
- pasa a En preparación, Enviado o Entregado (HU-48);
- tiene cualquier otro cambio de estado, incluida la cancelación automática (HU-49).

Cada cambio genera a lo sumo un correo, y los fallos se reintentan.

**Architecture:**
- Se fusionaron `feature/HU-43-correo-bienvenida`, que trae `NotificationLog`, `_deliver` y los reintentos, y `feat/pedidos_administrador`, que trae HU-41 y HU-42.
- `NotificationLog` gana `order` (FK que puede ser nula) y siete eventos de pedido. La unicidad es condicional: (`user`, `event`) para la bienvenida y (`order`, `event`) para los pedidos. Migración `notifications/0002_order_notifications`.
- `orders/services.py` llama a `_queue_status_email` en `create_order_from_cart` y en `change_order_status`. El registro nace en la misma transacción del cambio, y `transaction.on_commit` hace el envío.
- `notifications/services.py`:
  - `order_event_for` asigna el correo de cada transición;
  - `queue_order_email` registra el correo;
  - `_order_message` arma el mensaje;
  - `_deliver` elige el armado según el evento.
- Plantillas `emails/order.{txt,html}` y `_message.txt`, con un texto por evento, y el filtro `cop`.
- `run_scheduled_tasks` agrega `retried_emails` (`retry_failed_notifications`).

**Tech Stack:** Django 5.2, DRF, django-anymail con Resend en producción y Mailpit en local, y pytest.

**Spec:** HU-46 a HU-49 en `docs/backlog.md`; `docs/arquitectura.md` §5.5 y §7.3.

## Decisiones (P-16)

| Transición | Correo |
| --- | --- |
| Creación | `order_created` |
| Pendiente → Pago aprobado | `payment_approved` |
| Pendiente → Pago rechazado | `payment_rejected`, que informa además la cancelación |
| Pago rechazado → Cancelado | Ninguno (ya lo informó el anterior) |
| Pendiente → Cancelado | `order_cancelled` («Cancelaste tu pedido» o «sin confirmación del pago en 30 minutos») |
| → En preparación, Enviado o Entregado | `in_preparation`, `shipped`, `delivered` |

- El estado que muestra el correo es el de su evento, así un reintento tardío no muestra uno posterior.
- No incluye datos de pago ni notas del historial.
- No se usa la señal `order_status_changed`: se emite después del commit, así que si el proceso cae antes de enviar, el correo se pierde sin dejar registro para reintentarlo.

## Verificación

- `apps/notifications/tests/test_order_emails.py`: 14 pruebas de aceptación (los AC de HU-46 a HU-49, más los casos límite). La suite completa del backend da 585 pruebas en verde.
- Prueba manual en Mailpit: un pedido real de Palmira que recorre Pendiente → Aprobado → En preparación → Enviado → Entregado produjo 5 correos, con los ítems, el envío, el total en COP y el enlace `/pedidos/<n>`.
