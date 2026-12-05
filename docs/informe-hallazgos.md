# Informe de Auditoría Técnica y Puntos de Falla — RM Shop

> **Fecha:** 2026-12-03  
> **Rama analizada:** `feat/pedidos_administrador`  
> **Alcance:** Auditoría integral de las historias de usuario implementadas en backend y frontend: **Catálogo público (HU-1–6)**, **Auth y administración (HU-7–12)**, **Carrito y reservas (HU-13–15, HU-17–18)**, **Checkout, pagos y envíos (HU-19–28)**, **Pedidos del cliente (HU-29–32)**, **Admin catálogo e inventario (HU-33–37)** y **Admin pedidos (HU-39–42)**.  
> **Carga asumida:** múltiples compradores concurrentes (picos sobre variantes con bajo stock, doble pestaña y reintentos), tareas programadas cada 1 minuto vía `pg_cron` y despliegue en Render (1 worker Gunicorn `sync` sin disco persistente) + Vercel + Supabase Transaction Pooler.

---

## Resumen Ejecutivo

El núcleo transaccional de pedidos (`apps/orders`, HU-29–32 y HU-39–42) presenta una base sólida de forma aislada, pero **existen 8 fallas críticas que impiden un despliegue seguro a producción** en este estado, encabezadas por el bloqueo CORS de pagos en línea (`X-Idempotency-Key`), la pérdida/404 de imágenes en `production.py`, una condición de carrera + deadlock AB-BA entre carrito y checkout, posibles dobles cobros ante timeouts de MercadoPago y la falta de validación de reservas activas al ajustar o eliminar variantes de inventario.

| Severidad | Cantidad | Enfoque principal |
| :--- | :---: | :--- |
| **Críticos** | 8 | CORS de pagos, storage de medios en producción, carrera/deadlock carrito↔checkout, doble cobro por timeout, invariantes de stock/variantes, revocación y JWKS en Clerk |
| **Importantes** | 7 | Webhook MercadoPago, timeout del cron en Gunicorn, throttling en `OrderResultPage`, contratos rotos frontend↔backend (`previous_price`, `ListField`, envíos, `SignInPage`) y HTTP 500 por `DoesNotExist`/Pillow/`int4` |
| **Menores** | 3 | Configuración de despliegue/Supabase Pooler, validaciones menores/slashes inconsistentes y código muerto |

---

## 1. Hallazgos Críticos (Corregir antes de producción)

### 1. CORS bloquea el 100 % de los pagos en producción
- **Ubicación:** [config/settings/base.py](../apps/backend/config/settings/base.py#L118), [features/orders/api.ts](../apps/frontend/src/features/orders/api.ts#L156-L160)
- **Problema:** `useStartOrderPayment` envía el encabezado `X-Idempotency-Key` en `POST /api/v1/orders/{orderNumber}/payments`, pero `base.py` (y `production.py`) no configuran `CORS_ALLOW_HEADERS`. Los defaults de `django-cors-headers` no incluyen `x-idempotency-key`.
- **Escenario de falla:** En producción (frontend en Vercel y backend en Render en orígenes distintos), el preflight `OPTIONS` rechaza `Access-Control-Request-Headers: ..., x-idempotency-key` y el navegador bloquea todos los intentos de pago. No se detecta en pruebas con Vitest (mock de `fetch`) ni en DRF `APIClient`.
- **Corrección recomendada:** Agregar `"x-idempotency-key"` a `CORS_ALLOW_HEADERS` en `base.py` (extendiendo `default_headers`) y leer/persistir dicha clave en el backend (ver hallazgo #4).

### 2. Almacenamiento de imágenes roto (404 y pérdida de archivos) en producción
- **Ubicación:** [config/settings/production.py](../apps/backend/config/settings/production.py#L15-L18), [config/settings/base.py](../apps/backend/config/settings/base.py#L101-L107), [config/urls.py](../apps/backend/config/urls.py#L18-L19), [pyproject.toml](../apps/backend/pyproject.toml#L6-L20)
- **Problema:** `production.py` sobrescribe `STORAGES["default"]` fijando `FileSystemStorage` (anulando incluso `DEFAULT_FILE_STORAGE_BACKEND` de `base.py`), `pyproject.toml` no incluye `django-storages` ni `boto3` para Supabase Storage, y `config/urls.py` solo sirve `MEDIA_URL` cuando `DEBUG=True`.
- **Escenario de falla:** Con `DEBUG=False` en Render (contenedor sin disco persistente), cualquier imagen subida se escribe en `/app/media/...`, la API retorna `/media/products/...` y el cliente recibe **404 Not Found** inmediato (WhiteNoise solo sirve `STATIC_ROOT`), además de desaparecer en cada redeploy.
- **Corrección recomendada:** Instalar `django-storages[s3]` + `boto3` y configurar `STORAGES["default"]` para Supabase Storage en `production.py` mediante variables de entorno.

### 3. Carrera entre checkout y carrito: cobra un snapshot y descuenta otro + deadlock AB-BA
- **Ubicación:** [apps/orders/services.py](../apps/backend/apps/orders/services.py#L120-L176), [apps/cart/services.py](../apps/backend/apps/cart/services.py#L74-L108), [apps/cart/services.py](../apps/backend/apps/cart/services.py#L186-L197), [apps/cart/services.py](../apps/backend/apps/cart/services.py#L325-L410)
- **Problema:**
  1. `create_order_from_cart` bloquea `Cart`, lee `CartItem` sin `select_for_update`, crea `Order`/`OrderItem` y luego invoca `convert_cart_to_sale`, la cual vuelve a consultar `CartItem`; paralelamente, `add_to_cart` modifica `Cart`/`CartItem` sin bloquear `Cart`.
  2. Orden invertido de locks (deadlock AB-BA): `create_order_from_cart` bloquea `Cart -> ProductVariant`, mientras `update_cart_item_quantity` bloquea `ProductVariant -> Cart`.
- **Escenario de falla:** Si un cliente ejecuta `POST /api/v1/checkout` y en otra pestaña ejecuta `POST /api/v1/cart/items` o `PATCH /api/v1/cart/items/{id}`, el pedido puede quedar cobrado por `[A x 1]` mientras `convert_cart_to_sale` descuenta `[A x 2, B x 1]` (stock perdido y nunca devuelto si el pedido se cancela), o PostgreSQL aborta una transacción por deadlock (`HTTP 500`).
- **Corrección recomendada:** Unificar el orden canónico de bloqueo (`ProductVariant -> Cart -> CartItem`) en todos los servicios de carrito y checkout, y construir `OrderItem` exactamente a partir de los mismos `CartItem` bloqueados que consume `convert_cart_to_sale`.

### 4. Timeout de MercadoPago puede generar doble cobro
- **Ubicación:** [apps/payments/services.py](../apps/backend/apps/payments/services.py#L334-L356), [apps/payments/gateways/mercadopago.py](../apps/backend/apps/payments/gateways/mercadopago.py#L41-L97)
- **Problema:** `start_payment` ignora el header `X-Idempotency-Key` enviado por el frontend y crea un `Payment` con un nuevo `uuid4()`. Si la llamada HTTP a MercadoPago agota su timeout (`4s`) después de que MercadoPago procesó la orden, `_mark_payment_error` marca el intento como `PaymentStatus.ERROR` (fuera de `ACTIVE_PAYMENT_STATUSES`) y retorna `503`.
- **Escenario de falla:** El frontend vuelve a habilitar el formulario y al reintentar crea una **segunda fila `Payment` con otro `idempotency_key`**, produciendo un segundo `POST /v1/orders` distinto en MercadoPago.
- **Corrección recomendada:** Persistir/reutilizar la `idempotency_key` por intento lógico del cliente o conciliar el intento previo con `external_reference` antes de permitir un nuevo envío con clave distinta.

### 5. Retiro manual de stock (HU-37) y borrado de variante (HU-36) ignoran reservas activas e historial
- **Ubicación:** [apps/inventory/services.py](../apps/backend/apps/inventory/services.py#L40-L52), [apps/catalog/services.py](../apps/backend/apps/catalog/services.py#L477-L493)
- **Problema:** `adjust_variant_stock` solo comprueba `stock_quantity + delta >= 0`, sin restar las reservas activas (`StockReservation` con `expires_at > now()`). `delete_product_variant` únicamente valida `if variant.stock_quantity > 0:` (pese a mencionar *"o reservas activas"* en el mensaje), sin verificar `StockReservation`, `StockMovement` (`on_delete=CASCADE`) ni `OrderItem`.
- **Escenario de falla:** Con `stock_quantity = 5` y `4` unidades reservadas en carrito, el administrador retira `3` (`stock_quantity = 2`) rompiendo el checkout del cliente (`400 insufficient_stock`); o si retira las `5`, puede borrar la variante vía API destruyendo reservas vigentes y todo el historial de movimientos `StockMovement`.
- **Corrección recomendada:** En `adjust_variant_stock` exigir `new_stock >= active_reserved` al restar stock, y en `delete_product_variant` impedir la eliminación si existen reservas activas, `StockMovement` u `OrderItem` asociados.

### 6. Productos `draft`/`archived` siguen renovándose y comprándose desde el carrito
- **Ubicación:** [apps/cart/services.py](../apps/backend/apps/cart/services.py#L175-L228), [apps/orders/services.py](../apps/backend/apps/orders/services.py#L120-L177)
- **Problema:** `add_to_cart` verifica `ProductStatus.PUBLISHED`, pero `update_cart_item_quantity` y `create_order_from_cart` omiten esa validación. Además `update_cart_item_quantity` renueva `expires_at` a +15 minutos incluso enviando la misma cantidad o teniendo reserva vencida.
- **Escenario de falla:** Un cliente añade una prenda publicada; el administrador la archiva (`DELETE /api/v1/admin/products/{id}`) o la pasa a borrador; el cliente llama `PATCH /api/v1/cart/items/{id}` y completa `POST /api/v1/checkout`, comprando un producto retirado de tienda.
- **Corrección recomendada:** Verificar `variant.product.status == ProductStatus.PUBLISHED` tanto en `update_cart_item_quantity` como en `create_order_from_cart`.

### 7. Bypass de revocación de administrador (~60 s) y resurrección de usuario borrado por webhook
- **Ubicación:** [apps/users/services.py](../apps/backend/apps/users/services.py#L67-L78), [apps/users/services.py](../apps/backend/apps/users/services.py#L105-L133), [apps/users/permissions.py](../apps/backend/apps/users/permissions.py#L15-L26)
- **Problema:** `remove_administrator` revalida contra Clerk porque el JWT sigue válido ~60 s tras la baja, pero `invite_administrator`, `list_administrators` e `IsRMAdmin` confían únicamente en el JWT (y `User` local no tiene flag de inhabilitación). Adicionalmente, `_user_updated` ejecuta `update_or_create` sin verificar si el usuario ya fue anonimizado por `user.deleted`.
- **Escenario de falla:** (a) Durante los ~60 s posteriores a su eliminación, un ex-administrador puede llamar `POST /api/v1/admin/administrators` e invitar una nueva cuenta admin o mutar pedidos/productos con `actor_email=""`. (b) Si un webhook `user.updated` retrasado llega tras `user.deleted`, restaura datos personales sobre la fila anonimizada.
- **Corrección recomendada:** Revalidar contra Clerk en `invite_administrator`/`list_administrators` (o invalidar sesiones), agregar estado `is_active` local bloqueado al recibir `user.deleted`, e ignorar `user.updated` sobre usuarios marcados como eliminados.

### 8. Verificación JWT sin `CLERK_JWT_KEY` propaga HTTP 500 de red y bloquea Gunicorn hasta ~50 s
- **Ubicación:** [apps/users/clerk.py](../apps/backend/apps/users/clerk.py#L73-L82), [Dockerfile](../apps/backend/Dockerfile#L41)
- **Problema:** Con `CLERK_JWT_KEY` vacía, el SDK de Clerk consulta JWKS por HTTP con hasta 10 reintentos internos sin que `clerk.py` capture `httpx.HTTPError` (ni tampoco hay `CLERK_JWT_KEY` configurada por defecto); además cada `kid` desconocido o firma inválida provoca llamadas HTTP síncronas a Clerk.
- **Escenario de falla:** Latencia o fallo de red hacia `api.clerk.com` (o un ataque enviando JWTs con `kid` aleatorios) dispara `httpx.ConnectError` sin capturar (**HTTP 500**) o bloquea el único worker `sync` de Gunicorn por encima del timeout de 30 s (`WORKER TIMEOUT`).
- **Corrección recomendada:** Configurar `CLERK_JWT_KEY` en producción, capturar errores de red en `verify_session_token` devolviendo `ServiceUnavailable` (`503`), y ajustar workers/timeouts en `Dockerfile`.

---

## 2. Hallazgos Importantes (Fallas funcionales, contratos rotos y escala)

### 9. Webhook MercadoPago exige `type` en el cuerpo JSON y no valida ventana temporal (`ts`)
- **Ubicación:** [apps/payments/views.py](../apps/backend/apps/payments/views.py#L110-L120), [apps/payments/gateways/mercadopago.py](../apps/backend/apps/payments/gateways/mercadopago.py#L148-L165), [apps/users/clerk.py](../apps/backend/apps/users/clerk.py#L93-L106)
- **Problema:** `MercadoPagoWebhookView` comprueba `request.data.get("type") == "order"` sin considerar `request.query_params.get("type")`. `verify_webhook_signature` no valida frescura del timestamp `ts` (replay infinito). En paralelo, `users.clerk.verify_webhook` no captura `EmptyWebhookSecretError` si `CLERK_WEBHOOK_SECRET` tiene formato `"whsec_"` inválido (HTTP 500).
- **Escenario de falla:** Una notificación real enviada con `type=order` únicamente en query string responde `200 {"received": True}` sin actualizar nunca el estado del pedido.
- **Corrección recomendada:** Validar `(request.data.get("type") or request.query_params.get("type")) == "order"` y exigir tolerancia temporal sobre `ts` (p. ej. ±5 min).

### 10. Cron `cancel_expired_orders` corre síncrono sin `skip_locked` dentro del único worker
- **Ubicación:** [apps/core/views.py](../apps/backend/apps/core/views.py#L27-L38), [apps/payments/services.py](../apps/backend/apps/payments/services.py#L398-L420), [Dockerfile](../apps/backend/Dockerfile#L41)
- **Problema:** `ScheduledTasksView.post` ejecuta `cancel_expired_orders()` en línea, consultando órdenes vencidas sin `skip_locked` ni cota por lote, haciendo hasta `4s` de espera HTTP a MercadoPago por cada pedido vencido.
- **Escenario de falla:** Con 8 o más pedidos vencidos y MercadoPago lento (`8 × 4s = 32s`), Gunicorn aborta el único worker (`WORKER TIMEOUT` a los 30 s) y solapa corridas de `pg_cron` al minuto siguiente.
- **Corrección recomendada:** Acotar cada corrida por lote (ej. `[:10]`) o proteger con `pg_advisory_xact_lock`, y dimensionar workers/timeout en `Dockerfile`.

### 11. `OrderResultPage` quema la cuota de throttling de pagos y carece de soporte completo HU-31 / HU-32
- **Ubicación:** [features/orders/OrderResultPage.tsx](../apps/frontend/src/features/orders/OrderResultPage.tsx#L33), [features/orders/OrderResultPage.tsx](../apps/frontend/src/features/orders/OrderResultPage.tsx#L120-L156), [features/orders/OrderResultPage.tsx](../apps/frontend/src/features/orders/OrderResultPage.tsx#L302-L316), [features/orders/api.ts](../apps/frontend/src/features/orders/api.ts#L169-L179)
- **Problema:** Al montar `/pedidos/:numero`, `useSyncOrderPayment` siempre dispara `POST /orders/{numero}/payments/sync` (`throttle_scope = "payments"`, `10/min` en `LocMemCache` por proceso), incluso para pedidos ya pagados, enviados, entregados o cancelados. Además falta el botón `"Cancelar pedido"` (HU-32), muestra un mensaje falso (*"Tu pago fue rechazado o venció"*) ante cancelaciones voluntarias, y usa `key={h.created_at + h.to_status_label}` (colisión en transiciones simultáneas AC-HU-31-3).
- **Corrección recomendada:** Consultar `GET /orders/{numero}` por defecto, disparar `/payments/sync` solo cuando exista pago pendiente activo, integrar botón/diálogo de cancelación con `can_cancel` y usar `h.id` como `key`.

### 12. Tarifas de envío hardcoded en frontend y contrato `previous_price: null` roto
- **Ubicación:** [features/checkout/shippingZones.ts](../apps/frontend/src/features/checkout/shippingZones.ts#L8-L13), [apps/catalog/services.py](../apps/backend/apps/catalog/services.py#L158-L160), [features/admin/products/ProductForm.tsx](../apps/frontend/src/features/admin/products/ProductForm.tsx#L59-L65)
- **Problema:** `CheckoutPage` usa tarifas hardcoded en `shippingZones.ts` porque `apps/shipping` no expone `GET /shipping/quote` (HU-26). En paralelo, `update_product` usa `if previous_price is not None:` como centinela de "campo no enviado", ignorando `{"previous_price": null}` pese a que `ProductUpdateSerializer` permite `null`, y no valida `previous_price > price`.
- **Escenario de falla:** Cualquier cambio en `ShippingZone` en BD descoordina el total calculado en UI vs `POST /checkout`; y el administrador no puede retirar el precio anterior al terminar un descuento (`AC-HU-6-3`).
- **Corrección recomendada:** Exponer endpoint público de zonas/cotización desde `apps/shipping`, usar un objeto centinela `_UNSET` en `update_product` y validar `previous_price > price`.

### 13. Excepciones `DoesNotExist`, desbordamiento `int4` y decodificación Pillow sin capturar -> HTTP 500
- **Ubicación:** [apps/catalog/views.py](../apps/backend/apps/catalog/views.py#L207-L210), [apps/catalog/services.py](../apps/backend/apps/catalog/services.py#L251-L288), [apps/catalog/services.py](../apps/backend/apps/catalog/services.py#L344), [apps/catalog/services.py](../apps/backend/apps/catalog/services.py#L481), [apps/inventory/serializers.py](../apps/backend/apps/inventory/serializers.py#L11-L14), [apps/cart/services.py](../apps/backend/apps/cart/services.py#L186-L190)
- **Problema:** `delete_product_image`, `delete_product_variant`, `update_cart_item_quantity` y `convert_reservation_to_sale` llaman `.get(...)` sin capturar `DoesNotExist`; `StockAdjustmentInputSerializer.delta` carece de cotas para `int4` (`2147483647`); y `process_image` deja `exif_transpose`, `resize`, `convert` y `save` fuera del `try/except` después de `img.verify()` (que solo inspecciona cabeceras).
- **Escenario de falla:** Un ID inexistente/de otro producto, un `delta` grande vía API o un archivo JPG/PNG truncado tras la cabecera produce **HTTP 500 `internal_error`** (o picos de RAM en Render sin ajustar `MAX_IMAGE_PIXELS`).
- **Corrección recomendada:** Mapear `DoesNotExist` a `404`/`400`, acotar `delta` en el serializer y envolver toda la decodificación/procesamiento Pillow con límite estricto de píxeles.

### 14. Desalineaciones entre API y UI (`SignInPage`, `ProductDetailPage`, `CatalogSection`, `ProductVariants`, `client.ts`)
- **Ubicación:** [SignInPage.tsx](../apps/frontend/src/features/auth/SignInPage.tsx#L15), [ProductDetailPage.tsx](../apps/frontend/src/features/catalog/ProductDetailPage.tsx#L38-L63), [CatalogSection.tsx](../apps/frontend/src/features/catalog/CatalogSection.tsx#L22-L26), [ProductVariants.tsx](../apps/frontend/src/features/admin/products/ProductVariants.tsx#L201), [shared/api/client.ts](../apps/frontend/src/shared/api/client.ts#L43-L50), [apps/cart/services.py](../apps/backend/apps/cart/services.py#L367-L373)
- **Problema:**
  - `SignInPage` (`fallbackRedirectUrl="/"`) ignora `state.from` pasado por `RequireAuth` y `ProductDetailPage`.
  - `ProductDetailPage` bloquea variantes dispersas (muestra `"Agotado"` al cambiar a un color sin la talla previa) y presenta cualquier error 500/red como `"Producto no disponible"`.
  - `CatalogSection` conserva `selectedSlug` local al navegar a `/` y consulta categorías/`is_new`/`design` no entregados por el backend.
  - `ProductVariants` (`VariantRow`) dispara N peticiones `GET /stock-movements` en paralelo al editar productos con múltiples variantes en stock 0.
  - `normalizeFields` convierte errores de `ListField` (`dict` `{0: [...]}`) en `"[object Object]"`.
  - Cuando `release_expired_reservations` ya purgó una reserva, checkout responde `code="reservation_missing"` exponiendo `CartItem.id` interno (`El ítem #N...`), código no traducido por `formatPaymentErrorMessage`; y `add_to_cart` omite `fields={"max_available": ...}` en `out_of_stock`.

### 15. Brechas funcionales frente a `docs/backlog.md` y `docs/arquitectura.md`
- **Ubicación:** [docs/backlog.md](./backlog.md), [apps/users/permissions.py](../apps/backend/apps/users/permissions.py#L4-L12), [apps/frontend/src/features/admin/orders/OrdersPage.tsx](../apps/frontend/src/features/admin/orders/OrdersPage.tsx)
- **Problema:**
  - **HU-16 (aviso de cambio de precio en carrito):** sin implementar en backend ni checkout.
  - **HU-9 / HU-11:** sin cierre por 30 min de inactividad ni registro de accesos (`session.created`) de administradores; `IsCustomer` tampoco excluye cuentas con `role == "admin"`, permitiendo a administradores usar `/cart*` y `/checkout`.
  - **HU-33–37 / HU-39–42 en frontend:** `admin/orders/OrdersPage.tsx` permanece en `UnderConstruction`; y `create_product_variant` en backend acepta `stock_quantity > 0` sin generar `StockMovement`.

---

## 3. Hallazgos Menores (Despliegue, validaciones y limpieza)

### 16. Configuración de despliegue, Swagger y Supabase Transaction Pooler
- **Ubicación:** [config/settings/base.py](../apps/backend/config/settings/base.py#L84), [config/settings/production.py](../apps/backend/config/settings/production.py#L7), [config/urls.py](../apps/backend/config/urls.py#L7-L8)
- **Problema:** `DATABASES` no configura `disable_server_side_cursors=True` ni `ssl_require=True` por defecto (requerido para Transaction Pooler en puerto 6543); `SECURE_SSL_REDIRECT = True` no exime `/api/v1/health`; `/api/v1/schema/` y `/api/v1/docs/` quedan públicos en producción; y faltan `render.yaml` y `apps/frontend/vercel.json` (sin rewrites SPA, las recargas directas en Vercel devolverán 404).

### 17. Validaciones menores, atomicidad de almacenamiento, slashes y consultas públicas
- **Ubicación:** [apps/catalog/services.py](../apps/backend/apps/catalog/services.py#L346-L368), [apps/orders/views.py](../apps/backend/apps/orders/views.py#L121), [apps/orders/views.py](../apps/backend/apps/orders/views.py#L148), [apps/catalog/views.py](../apps/backend/apps/catalog/views.py#L344-L355)
- **Problema:** `reorder_product_images` acepta IDs duplicados por comparar solo `set(...)`; `delete_product_image` elimina del storage antes del commit; `OrderHistoryView` y `OrderCancelView` pasan texto personalizado a `exceptions.NotFound` (que `api_exception_handler` sobrescribe con `"No encontramos lo que buscas."`); `users/urls.py`, `core/urls.py` y `admin/products` carecen de rutas espejo con `/` final; y `_published_products_queryset` usa `.filter(variants__isnull=False).distinct()` sin paginación ni `Cache-Control`.

### 18. Código muerto o sin uso en producción
- **Ubicación:** [apps/cart/services.py](../apps/backend/apps/cart/services.py#L232-L250), [apps/cart/services.py](../apps/backend/apps/cart/services.py#L416-L440), [config/settings/production.py](../apps/backend/config/settings/production.py#L11-L12)
- **Elementos identificados:** `convert_reservation_to_sale` (solo tests), `release_expired_reservations(delete_cart_items=True)` / `--remove-items` (contradice mantener `"Tu reserva expiró"`), rutas anidadas `/admin/products/<pid>/variants/<vid>/stock*`, estado `"none"` en `CartItemOutputSerializer`, y `SESSION_COOKIE_SECURE`/`CSRF_COOKIE_SECURE`/`CSRF_TRUSTED_ORIGINS` sin middleware de sesión o CSRF activo.

---

## Alcance No Ejecutado en Runtime

- No se ejecutaron las suites frontend (`vitest`, `pnpm typecheck`, `pnpm build`) ni las suites backend fuera de `apps/orders/` + `apps/payments/tests/test_payment_results.py` (en ejecución local previa, `test_payments.py` falló con 429 por caché de throttling compartida y Docker Desktop estaba detenido para PostgreSQL 17).
- No se inspeccionó el módulo `chatbot` (`apps/chatbot` aún no existe) ni `notifications` (`apps/notifications/models.py` vacío), ni la configuración desplegada real en Render, Vercel o Supabase `pg_cron`.
