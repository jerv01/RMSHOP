# Sprint 4: entrega local de HU-61, HU-62, HU-62b, HU-63 y HU-64

## Validación previa a publicación — 11 de diciembre de 2026

El usuario confirmó que finalizaron las pruebas manuales del Sprint 4 y autorizó commit y push exclusivamente a `origin/feat/frontend-accesibilidad-marca-hu61-64`. El Pull Request será creado manualmente por el usuario con base `develop`. Esta actualización reemplaza los pendientes de revisión manual y la restricción de publicación local de las entregas históricas documentadas más abajo.

El footer incluye el símbolo monocromático decorativo de Instagram de 16 px, sin dependencias nuevas; mantiene el perfil oficial, el nombre accesible, la apertura en pestaña nueva y la seguridad del enlace. Las pruebas del footer cubren 25 casos.

Se volvió a ejecutar la suite completa dentro del contenedor frontend: **285/285 pruebas aprobadas en 22 archivos**, con dos workers. La revisión de los 46 archivos de la entrega confirmó el alcance de las cinco HU y excluyó los `.env` locales, credenciales reales y archivos temporales. `.env.example` documenta únicamente configuración pública y mantiene vacías las claves de proveedores.

Los apartados siguientes conservan los resultados y el inventario de las entregas anteriores como historial.

## Actualización HU-64 — 11 de diciembre de 2026

La clienta confirmó `https://www.instagram.com/rm_2024w/`. Se configuró `VITE_RM_INSTAGRAM_URL` en `apps/frontend/.env` (archivo local ignorado por Git) y se actualizó `.env.example` con el perfil oficial. El pendiente de recibir la URL mencionado en el informe original queda resuelto.

Docker Compose ya carga ese archivo mediante `env_file`; no fue necesario modificar Compose, Dockerfile ni componentes. Se aplicó el cambio con `docker compose up -d --no-deps --force-recreate frontend`, recreando únicamente el frontend. Un simple `docker compose restart frontend` no actualiza el entorno del contenedor. No hace falta otro reinicio después de esta ejecución.

Comprobación dentro de Docker: 24/24 pruebas del layout aprobadas y ESLint sin errores. Se verificaron la URL oficial, el nombre accesible exacto «Instagram de RM», `target="_blank"`, `rel="noopener noreferrer"` y un único footer compartido en las rutas públicas (catálogo, categoría, producto, ingreso, registro, alias de ingreso, legales y página no encontrada). Vite sirve la URL oficial en el módulo de configuración y el contenedor presenta estado saludable. La apertura visual del perfil en navegador no se realizó, conservando la restricción de no controlar el navegador.

Todo permanece local, sin commit, push ni PR. Los apartados siguientes conservan la evidencia de la entrega original del 10 de diciembre.

Fecha de revisión: 10 de diciembre de 2026 (America/Bogota).

Implementación local basada en `origin/develop`. La aceptación visual, el zoom real, los lectores de pantalla y los proveedores externos requieren la revisión manual descrita al final. No se declara conformidad global con WCAG.

## A. Git

- Rama: `feat/frontend-accesibilidad-marca-hu61-64`.
- Origen y HEAD: `cdba1d8d1b28d1640245ec2929ebeb0708df2f0f`.
- Se ejecutaron `git status`, `git fetch origin` y la creación de la rama desde `origin/develop` actualizado. El árbol inicial estaba limpio y no había un merge pendiente.
- `develop` no se modificó. No se crearon otras ramas.
- Los cambios quedan sin preparar en el índice, exclusivamente locales. No hubo commit, push, PR, merge ni rebase.
- No se modificaron backend, credenciales, contratos de API, dependencias ni lockfiles. No se realizaron pagos reales ni operaciones sobre datos de desarrollo.

El inventario exacto de archivos y el estado final se incluyen al final del documento.

## B. Auditoría e implementación por historia

Se consultaron antes de implementar los criterios suministrados y `docs/backlog.md`, sección Épica 12 (HU-61 a HU-64). Sus criterios coinciden con los del encargo. No se contó con un enlace o una conexión directa a Taiga para verificar cambios remotos posteriores; no se afirma haber consultado Taiga en vivo.

La auditoría incluyó estilos, layouts, rutas, logo, feedback compartido, catálogo, detalle, API y tipos de imágenes, carga de fotografías, chatbot, los cuatro formularios de autenticación, configuración y localización de Clerk, checkout, pagos, productos, administradores, inventario, documentos legales, cliente HTTP y pruebas existentes.

### HU-61: imágenes

Antes: catálogo y detalle ya conservaban `alt_text` y resolvían valores vacíos mediante `trim()` y nombre del producto. En administración se utilizaba directamente `image.alt_text`; el logo repetía la marca visible y la imagen de respaldo podía anunciarse como una fotografía inexistente. ChatProductCard no presenta fotografías y sus iconos funcionales ya tienen botones con nombres accesibles.

Cambios:

- ProductImages recibe el nombre real del producto desde ProductEditPage y lo usa cuando `alt_text` falta o contiene espacios. La vista previa utiliza la descripción escrita o el nombre del producto.
- BrandLogo usa `alt=""`, porque la marca RM Shop ya aparece como texto en el componente.
- El logo decorativo de respaldo del catálogo usa `alt=""` cuando no hay fotografía. Una fotografía real mantiene su descripción propia o el nombre de la prenda.
- Los enlaces de las tarjetas obtienen un único nombre de su título, sin concatenar innecesariamente descripción de imagen, categoría y precios. Las imágenes conservan su propio texto alternativo para navegación por imágenes.
- Se preservan descripciones diferentes de frente, espalda y detalles; no se modifica el contrato del backend ni HU-35.

Componentes: BrandLogo, CatalogSection, ProductImages y ProductEditPage; ProductDetailPage fue auditado y conserva su respaldo existente.

Criterios: AC-HU-61-1, -2 y -3 implementados y comprobados mediante consultas al árbol accesible en Testing Library. Pendiente escuchar el resultado con lector de pantalla real, incluidos los recursos generados internamente por Clerk.

Riesgo y pruebas: no confundir el logo de respaldo con una foto real. Pruebas de descripciones propias, vacías, con espacios, galería de tres imágenes, logo decorativo y nombres funcionales.

### HU-62: contraste y legibilidad

Antes: existían tokens monocromáticos y estilos de foco, pero el gris secundario y algunos acentos no alcanzaban 4.5:1 sobre todos los fondos utilizados. Algunos botones deshabilitados reducían toda su opacidad. Había contenido principal de 14 px y diálogos sin límite de altura.

Cambios:

- Gris secundario: `#767677` → `#626264`.
- Rojo de ofertas y errores: `#e4002b` → `#c90026`.
- Advertencia: `#b26a00` → `#805000`.
- Clerk y el Brick reciben los mismos ajustes de contraste mediante su configuración existente.
- Placeholders con color secundario y opacidad explícita. Botones deshabilitados con texto y fondo sólidos; se evita que el hover reduzca su contraste.
- Base de texto de `1rem` y contenido principal de producto, carrito, checkout, pedidos, documentos legales y conversación en 16 px. Se mantienen textos auxiliares de 12/14 px para metadatos, ayudas, etiquetas y controles.
- Formularios conservan entradas de 16 px; se ajustaron también la invitación administrativa y el editor del chat.
- Se permite encoger columnas y fieldsets, partir cadenas largas y desplazar verticalmente diálogos dentro de la altura disponible. Los botones de confirmación pueden reorganizarse en varias líneas.

Componentes: index.css, providers, PaymentMethodForm, layouts, páginas de autenticación, catálogo, carrito, checkout, pedidos, legales, tabla e invitación administrativas y chatbot.

Criterios: AC-HU-62-1 y -2 cubiertos por cálculos de luminancia relativa WCAG sobre los tokens reales del código. AC-HU-62-3 queda pendiente de la prueba de zoom real; los cambios de reflujo son preventivos y no equivalen a una inspección visual.

Riesgo y pruebas: estilos internos del proveedor, estados hover y la combinación de contenido extenso con zoom requieren navegador. La suite incluye 22 combinaciones de contraste y una comprobación estática de texto base, placeholders y foco.

### HU-62b: teclado y foco

Antes: categorías y variantes eran botones nativos con `aria-pressed`; cuenta utilizaba enlaces/botones; administración y cancelación de pedidos utilizaban Radix. El selector de pago usaba botones con `role="radio"` sin el comportamiento completo de flechas. El chat manejaba Escape manualmente y la cancelación devolvía el foco a «Actualizar estado».

Cambios:

- Radios nativos agrupados por fieldset para seleccionar débito/PSE con Tab, flechas y Espacio. Se conserva el Brick montado al cambiar de medio de pago.
- Chat con Dialog de Radix no modal: foco de apertura, Escape, recuperación del foco y salida mediante Tab sin atrapar al usuario. Se mantiene disponible el resto de la tienda y no se cierra accidentalmente por interactuar fuera.
- Cancelación de pedido: al cerrar sin cancelar, Radix devuelve el foco al botón que abrió el diálogo. Si la cancelación elimina ese botón, se utiliza «Actualizar estado» como respaldo.
- Enlaces para saltar al contenido en tienda y administración; contorno existente reforzado con respaldo blanco para distinguirlo junto a fondos oscuros.
- El Brick queda `inert` mientras se procesa una operación, evitando nuevas interacciones de teclado durante ese estado.

Componentes: PaymentMethodForm, ChatWidget, OrderResultPage, StoreLayout, AdminLayout e index.css.

Criterios: AC-HU-62b-1 y -2 cubiertos en pruebas de DOM/teclado; AC-HU-62b-3 se comprueba con un flujo de carrito → checkout → pago simulado operado mediante tabulación, escritura y Enter. Otra regresión selecciona variantes y agrega al carrito mediante teclado, conservando las comprobaciones del token y del payload. El SDK real requiere aceptación manual.

Riesgo y pruebas: JSDOM no dibuja el contorno, no reproduce la interfaz bancaria ni demuestra el funcionamiento de un iframe real. Las confirmaciones nativas del navegador y los menús externos deben revisarse manualmente. Se conservan las pruebas existentes de los diálogos administrativos y de pedidos.

### HU-63: formularios

Antes: checkout detenía la validación al primer error y solo la dirección tenía mensaje asociado. PSE presentaba un error global por vez. ProductForm ya utilizaba React Hook Form y Zod para errores simultáneos; invitación e inventario ya tenían parte de las asociaciones accesibles. Los documentos legales detenían la validación en el primer campo. Clerk ya estaba localizado con `esES`, incluido el mensaje de correo duplicado.

Cambios:

- Checkout valida municipio, dirección, destinatario y teléfono en una ejecución; muestra todos los errores, preserva valores correctos e impide crear pedidos cuando hay errores locales.
- PSE valida por campo y muestra sus errores simultáneamente. Si se envía PSE desde checkout, también se comprueban los datos de envío aunque PSE tenga errores.
- Los nombres y teléfonos de PSE prellenados pueden vaciarse y corregirse sin que se repongan automáticamente los valores anteriores.
- Hook compartido `useFieldErrors`: identificadores únicos con `useId`, `aria-invalid`, `aria-describedby`, mensajes `role="alert"` y limpieza independiente del error al editar el campo.
- Errores de validación del backend asociados a controles de envío, PSE, reintento de pago, productos, variantes y documentos legales.
- ProductForm conserva Zod, agrega anuncios accesibles y evita colisiones de IDs. Variantes y documentos legales muestran errores locales simultáneos. Inventario ya asociaba la validación de cantidad mediante `aria-describedby` y `role="alert"`; se conserva.
- Las respuestas 500 conservan su código para manejar los casos de negocio conocidos, pero no exponen mensaje interno ni detalles de campos. Se conservan mensajes comprensibles de red y los mensajes específicos de pasarela.
- No se reconstruye autenticación. Clerk conserva localización y rutas de acceso, registro e invitación; la recuperación de contraseña continúa dentro de SignIn. Se ajusta su presentación, tamaño y contraste.

Componentes: CheckoutPage, PaymentMethodForm, useFieldErrors, ProductForm, ProductVariants, LegalAdminPage, InviteForm, cliente HTTP, Feedback y presentación de errores/reintentos de pedidos.

Criterios: AC-HU-63-1, -2 y -3 cubiertos para los formularios propios mediante pruebas automatizadas. La validación local cumple la medición descrita abajo. Los campos internos, los anuncios, la conservación de valores y la recuperación de contraseña de Clerk necesitan prueba con una sesión real del proveedor.

Se mantienen creación y reutilización del mismo pedido, tokenización, claves de idempotencia, redirecciones PSE y estados de pago. Las pruebas existentes de pagos y reintentos se conservan; solo se actualizan expectativas de mensajes 500 saneados y del destino de foco exigido por HU-62b.

### HU-64: Instagram

Antes: no había enlace ni configuración oficial en el repositorio/documentación revisados.

Cambios:

- `VITE_RM_INSTAGRAM_URL` documentada en `apps/frontend/.env.example` y leída en `shared/lib/env.ts`.
- Se admite un perfil HTTPS en `instagram.com` o `www.instagram.com`; se rechazan hosts parecidos, credenciales, puertos alternativos, parámetros de redirección y rutas de publicaciones u otras secciones.
- Si falta la URL o es inválida, se omite el enlace. No hay perfil ficticio configurado.
- El único footer público muestra «Instagram» con nombre accesible exacto «Instagram de RM», `target="_blank"` y `rel="noopener noreferrer"`. No se agregan otras redes sociales.
- La configuración es pública y se incorpora al build: requiere reiniciar Vite o reconstruir la versión de producción tras cambiarla.

Componentes: StoreLayout, env, vite-env.d.ts y `.env.example`.

Criterios: atributos y nombre accesible de AC-HU-64-2/-3 comprobados con un perfil marcado expresamente como fixture en las pruebas. AC-HU-64-1 está bloqueado por la URL oficial de la clienta. La apertura real y la continuidad de la pestaña original con Instagram caído quedan pendientes de comprobación en navegador.

## C. Evidencia de accesibilidad

### Contraste

Se calcula luminancia sRGB lineal y `(L_claro + 0.05) / (L_oscuro + 0.05)`; no se estima visualmente.

| Texto                 | Blanco `#ffffff` | Superficie `#eceff1` | Superficie alternativa `#f5f5f5` |
| --------------------- | ---------------: | -------------------: | -------------------------------: |
| Negro                 |          21.00:1 |              18.18:1 |                          19.26:1 |
| Secundario `#626264`  |           6.09:1 |               5.27:1 |                           5.58:1 |
| Rojo `#c90026`        |           5.98:1 |               5.18:1 |                           5.49:1 |
| Éxito `#1f7a5c`       |           5.25:1 |               4.55:1 |                           4.82:1 |
| Advertencia `#805000` |           6.85:1 |               5.93:1 |                           6.28:1 |

También se comprobaron texto blanco sobre negro/rojo/gris, mensajes sobre fondos de error/éxito/advertencia y avisos con fragmentos sobre superficie. Todas las combinaciones comprobadas superan 4.5:1. La menor de la matriz es 4.55:1. Esto no sustituye medir colores computados en todas las pantallas y estados renderizados del navegador.

### Tiempo de validación

Medición con Node 26.12.1 y Testing Library sobre JSDOM, reloj `performance.now()`, desde la activación hasta verificar todos los errores renderizados:

- Envío: **118,1 ms**.
- PSE: **39,2 ms**.

Ambos casos tienen aserción de máximo 1.000 ms. La medición incluye el evento y las comprobaciones de DOM; no representa latencia del backend, de Clerk, de Mercado Pago ni de red. No se promete un tiempo máximo para respuestas de servidores externos.

### Alcance verificado

| Tipo de evidencia                            | Resultado                                                                                                       |
| -------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| Inspección estática                          | Imágenes, semántica, rutas, configuración de proveedores, colores y estilos de foco/reflujo revisados           |
| DOM automatizado                             | Nombres accesibles, asociaciones de errores, mensajes, teclado, foco, diálogos y navegación con Testing Library |
| Auditoría estática de accesibilidad          | ESLint con `jsx-a11y`, sin errores; sin dependencias nuevas                                                     |
| Navegador real / auditoría renderizada       | Pendiente; no se controló el computador ni navegador del usuario                                                |
| Zoom real 200 %                              | Pendiente, no simulado como cumplimiento                                                                        |
| Lector de pantalla                           | Pendiente                                                                                                       |
| SDK de Clerk, Brick y portal bancario reales | Pendiente; pruebas locales utilizan mocks                                                                       |

## D. Verificaciones técnicas y regresión

### Lint

ESLint completo del frontend: aprobado, sin errores ni advertencias.

### Typecheck

`tsc --noEmit`: aprobado con Node 26.12.1.

### Suite del frontend

**280/280 pruebas aprobadas en 22 archivos**, incluidas **63 pruebas nuevas** frente a las 217 originales. Ejecución final con Node 26.12.1 y `--maxWorkers=2`, duración 28,96 s. La suite conserva los casos anteriores de catálogo, acceso y roles, carrito, reservas, checkout, pagos, pedidos de cliente y administrativos, productos, inventario, chatbot y legal/postventa.

Nuevas comprobaciones: imágenes y respaldos, galería, controles funcionales, 22 combinaciones de contraste, configuración de Instagram en rutas públicas, tabulación, flechas, Enter y Espacio, cierre y recuperación de foco, errores simultáneos, asociaciones ARIA, conservación de datos, errores de backend/red/500 y bloqueo de creación de pedido. Se refuerza el recorrido de compra por teclado con pago simulado. Una ejecución con cuatro workers tuvo timeouts en dos casos bajo carga (incluida una prueba administrativa existente); la ejecución final con dos workers aprobó la suite completa sin aumentar timeouts, omitir casos o modificar aserciones.

### Build

Build de producción aprobado. Vite informa advertencias de anotaciones de comentarios de Zod y de un chunk principal de aproximadamente 678 kB minificado; no impiden compilar. No se modifica la arquitectura o el empaquetado fuera del alcance solicitado.

### Formato

Prettier completo del frontend: aprobado.

### Diff

`git diff --check`: aprobado. Git puede avisar sobre normalización CRLF → LF en `.env.example`; no es un error de whitespace.

### Backend

**293 pruebas pertinentes aprobadas**: catálogo público, imágenes administrativas, envíos, pedidos, pagos, legal y correos/notificaciones. Se ejecutaron con SQLite en memoria y servicios externos simulados, sin tocar la base de desarrollo ni realizar cobros.

La ejecución inicial produjo 274 aprobadas y 19 fallos por contaminación entre casos de la caché del throttle de pagos (respuestas 429). Se repitió con un plugin temporal de pytest que limpia exclusivamente la caché local en memoria antes y después de cada caso. Los límites dentro de cada caso permanecen activos. Con ese aislamiento, 293/293 aprobadas. No se cambiaron archivos del backend ni se deshabilitaron controles de producción.

### Docker

`docker compose ps` no pudo conectar con `dockerDesktopLinuxEngine`: el motor no estaba disponible. No se iniciaron, borraron ni recrearon servicios o volúmenes. Sigue pendiente comprobar frontend + Django + PostgreSQL juntos con Docker activo. SQLite no demuestra el comportamiento específico de PostgreSQL.

### Reproducción del frontend

Con Node >=26.12.1 y las dependencias del lockfile instaladas, desde `apps/frontend`:

```powershell
pnpm lint
pnpm typecheck
pnpm exec vitest run --maxWorkers=2
pnpm build
pnpm exec prettier --check .
git diff --check
```

En esta sesión se invocaron directamente los mismos CLI de `node_modules` con Node 26.12.1 obtenido en la caché de npm. Se evitó que el pnpm global 11 intentara reinstalar el árbol administrado por la versión declarada en el proyecto. No se alteraron package.json ni el lockfile.

## E. Riesgos y dependencias pendientes

- Clerk mantiene sus formularios, validación y recuperación. La aplicación controla configuración y localización, pero la semántica interna y el comportamiento con sesiones reales pertenecen al SDK. No se cambió configuración remota ni credenciales.
- Mercado Pago mantiene el Brick y la tokenización oficial. Sus iframes y el banco PSE deben comprobarse en modo de pruebas; los mocks no acreditan accesibilidad de terceros.
- Pendientes zoom 200 %, foco visual real, reflujo móvil/escritorio, tablas extensas y confirmaciones nativas. Las correcciones de estilo necesitan aceptación visual con la identidad actual.
- URL oficial de Instagram pendiente de la clienta; no se puede validar el perfil correcto hasta recibirla.
- Docker/PostgreSQL no se verificaron por el motor detenido. Los resultados backend indicados corresponden a SQLite en memoria con aislamiento de caché de pruebas.
- No se encontraron regresiones en las pruebas aprobadas; no se extrapola esta conclusión a integración externa o conformidad WCAG global.

## F. Procedimiento concreto de aceptación manual

Usar un entorno de pruebas con cuentas ya autorizadas y catálogo de desarrollo. No efectuar pagos reales ni eliminar productos o pedidos existentes.

### 1. HU-61: fotografías y lector de pantalla

1. Abrir catálogo y detalle de una prenda que tenga descripciones diferentes de frente y espalda. Navegar por imágenes con el lector de pantalla.
2. Esperado para AC-HU-61-1: anunciar cada descripción registrada, conservando sus diferencias.
3. En una fixture aislada, probar `alt_text` vacío y con espacios. Esperado para AC-HU-61-2: anunciar el nombre real del producto. La API HU-35 puede completar ese valor antes de enviarlo al frontend.
4. Recorrer el encabezado y una tarjeta sin fotografía. Esperado para AC-HU-61-3: omitir los logos decorativos, mantener el enlace comprensible y no anunciar rutas ni nombres de archivo.
5. Revisar las fotos y la vista previa del administrador sin guardar cambios ni eliminar archivos. Los controles de mover/eliminar deben anunciar su propósito y número de foto.

### 2. HU-62: contraste y zoom 200 %

1. En herramientas de desarrollo del navegador, medir el color computado de texto/fondo en catálogo, detalle, carrito, checkout y panel. Revisar ayudas, placeholders, errores, éxito, botones seleccionados/deshabilitados y hover.
2. Esperado para AC-HU-62-1/-2: relación >=4.5:1 para los textos cubiertos, contenido principal >=16 px, paleta monocromática conservada e información de estado expresada también con texto.
3. Ajustar el zoom real del navegador a 200 % mediante su menú. Probar escritorio y viewport móvil, recorridos largos y textos extensos.
4. Abrir chat y diálogos; completar formularios sin enviarlos a servicios reales. Esperado para AC-HU-62-3: contenido esencial visible, tarjetas y botones reorganizados, formularios utilizables y ausencia de superposiciones o scroll horizontal innecesario. En tablas, revisar que el desplazamiento propio permita acceder a toda la información.
5. Regresar al 100 % y comparar legibilidad e identidad visual.

### 3. HU-62b: solo teclado

1. Recargar catálogo, dejar el mouse aparte y usar Tab. El primer enlace debe permitir saltar al contenido. Usar Shift+Tab para comprobar el orden inverso.
2. Activar categorías con Espacio, abrir producto con Enter, seleccionar color y talla con Enter/Espacio y agregar una variante disponible. Esperado para AC-HU-62b-1: controles en orden lógico y foco claramente visible.
3. Ir al carrito y checkout con enlaces de teclado; escribir dirección, teléfono y destinatario; cambiar débito/PSE con flechas y Espacio. Esperado para AC-HU-62b-3: poder completar el flujo. La autorización final debe hacerse exclusivamente con sandbox/fixtures de prueba del proveedor, nunca con un cobro real.
4. Abrir el chat, escribir, recorrer sus enlaces, salir con Tab y cerrarlo con Escape. El foco debe regresar a «Abrir asistente de RM Shop» y permitir continuar por la tienda.
5. Abrir una confirmación de cancelación o de administración y pulsar Escape sin confirmar cambios. Esperado para AC-HU-62b-2: cerrar y enfocar el botón que la abrió. Verificar también Cancelar/Volver y las confirmaciones nativas de fotografías/inventario sin ejecutar acciones destructivas.

### 4. HU-63: errores simultáneos

1. En checkout, seleccionar PSE y dejar dirección, destinatario y teléfono vacíos; vaciar nombre/apellido del titular y mantener documento inválido. Enviar el formulario inválido.
2. Esperado para AC-HU-63-1/-2: aparecen simultáneamente mensajes específicos junto a todos los campos inválidos; los controles tienen `aria-invalid="true"` y `aria-describedby` apunta a un mensaje existente. El lector debe anunciar los errores. No debe registrarse ningún POST `/checkout` ni de pago.
3. Corregir un campo. Esperado: su error se retira al editarlo; los demás permanecen y los datos correctos se conservan. Reenviar con campos todavía inválidos debe volver a marcarlos sin crear pedido.
4. Con mocks o herramientas de desarrollo aisladas, simular validación 400, desconexión y un 500 con detalle técnico. Esperado para AC-HU-63-3: 400 asociado al campo correspondiente; red/500 con mensaje comprensible y sin stack trace, claves ni información interna. No repetir compras reales para provocar errores.
5. Abrir ingreso, registro y recuperación de Clerk con datos de prueba: comprobar español, mensajes visibles, conservación de campos válidos, teclado y anuncios accesibles. Revisar también edición de productos, variantes, inventario y documentos legales sin guardar datos falsos.
6. Medir el tiempo de validación local desde el envío hasta el mensaje visible; debe ser <=1 s en condiciones normales. Registrar separadamente los tiempos de respuesta de backend y terceros.

### 5. HU-64: perfil oficial

1. Recibir la URL de la clienta y colocarla en `VITE_RM_INSTAGRAM_URL` de la configuración local. Reiniciar Vite o reconstruir el frontend.
2. Revisar catálogo, producto, acceso y páginas legales: un único footer debe mostrar el enlace visible «Instagram». El nombre accesible debe ser exactamente «Instagram de RM» (AC-HU-64-3).
3. Activarlo con Enter. Esperado para AC-HU-64-1: abrir una nueva pestaña con el perfil confirmado por la clienta; la pestaña de la tienda sigue abierta.
4. Simular que Instagram no carga y volver a la tienda. Esperado para AC-HU-64-2: se conserva la navegación, el estado de la tienda y su funcionamiento.
5. Retirar la variable o probar una URL ajena a Instagram. Esperado: no hay enlace roto ni perfil ficticio. Restaurar únicamente la URL oficial confirmada.

## Inventario y resultados finales

Resultados: 280/280 frontend (22 archivos, 63 pruebas nuevas), 293/293 backend con aislamiento de caché; lint, typecheck, build de producción, formato y diff check aprobados.

Archivos modificados: 41. Archivos nuevos: 5 (incluye este informe). Todos los cambios están sin staging.

### Archivos modificados

- `apps/frontend/.env.example`
- `apps/frontend/src/app/layouts/AdminLayout.tsx`
- `apps/frontend/src/app/layouts/StoreLayout.tsx`
- `apps/frontend/src/app/providers.tsx`
- `apps/frontend/src/features/admin/adminFlows.test.tsx`
- `apps/frontend/src/features/admin/administrators/AdministratorsTable.tsx`
- `apps/frontend/src/features/admin/administrators/InviteForm.tsx`
- `apps/frontend/src/features/admin/legal/LegalAdminPage.tsx`
- `apps/frontend/src/features/admin/products/ProductEditPage.tsx`
- `apps/frontend/src/features/admin/products/ProductForm.tsx`
- `apps/frontend/src/features/admin/products/ProductImages.tsx`
- `apps/frontend/src/features/admin/products/ProductVariants.tsx`
- `apps/frontend/src/features/auth/AdminSignInPage.tsx`
- `apps/frontend/src/features/auth/AdminSignUpPage.tsx`
- `apps/frontend/src/features/auth/SignInPage.tsx`
- `apps/frontend/src/features/auth/SignUpPage.tsx`
- `apps/frontend/src/features/cart/CartPage.test.tsx`
- `apps/frontend/src/features/cart/CartPage.tsx`
- `apps/frontend/src/features/cart/cartFlows.test.tsx`
- `apps/frontend/src/features/catalog/CatalogSection.tsx`
- `apps/frontend/src/features/catalog/ProductDetailPage.tsx`
- `apps/frontend/src/features/catalog/catalogFlows.test.tsx`
- `apps/frontend/src/features/chatbot/ChatProductCard.tsx`
- `apps/frontend/src/features/chatbot/ChatWidget.test.tsx`
- `apps/frontend/src/features/chatbot/ChatWidget.tsx`
- `apps/frontend/src/features/checkout/CheckoutPage.tsx`
- `apps/frontend/src/features/checkout/PaymentMethodForm.tsx`
- `apps/frontend/src/features/checkout/paymentFlows.test.tsx`
- `apps/frontend/src/features/legal/LegalDocumentPage.tsx`
- `apps/frontend/src/features/legal/legalFlows.test.tsx`
- `apps/frontend/src/features/orders/OrderResultPage.tsx`
- `apps/frontend/src/features/orders/OrdersListPage.tsx`
- `apps/frontend/src/features/orders/api.ts`
- `apps/frontend/src/features/orders/customerOrders.test.tsx`
- `apps/frontend/src/index.css`
- `apps/frontend/src/shared/api/client.test.ts`
- `apps/frontend/src/shared/api/client.ts`
- `apps/frontend/src/shared/lib/env.ts`
- `apps/frontend/src/shared/ui/BrandLogo.tsx`
- `apps/frontend/src/shared/ui/Feedback.tsx`
- `apps/frontend/src/vite-env.d.ts`

### Archivos nuevos

- `apps/frontend/src/app/layouts/StoreLayout.test.tsx`
- `apps/frontend/src/features/checkout/accessibility.test.tsx`
- `apps/frontend/src/shared/ui/contrast.test.ts`
- `apps/frontend/src/shared/ui/useFieldErrors.tsx`
- `docs/sprint4-frontend-accesibilidad-marca.md`

### git status --short --branch

```text
## feat/frontend-accesibilidad-marca-hu61-64...origin/develop
 M apps/frontend/.env.example
 M apps/frontend/src/app/layouts/AdminLayout.tsx
 M apps/frontend/src/app/layouts/StoreLayout.tsx
 M apps/frontend/src/app/providers.tsx
 M apps/frontend/src/features/admin/adminFlows.test.tsx
 M apps/frontend/src/features/admin/administrators/AdministratorsTable.tsx
 M apps/frontend/src/features/admin/administrators/InviteForm.tsx
 M apps/frontend/src/features/admin/legal/LegalAdminPage.tsx
 M apps/frontend/src/features/admin/products/ProductEditPage.tsx
 M apps/frontend/src/features/admin/products/ProductForm.tsx
 M apps/frontend/src/features/admin/products/ProductImages.tsx
 M apps/frontend/src/features/admin/products/ProductVariants.tsx
 M apps/frontend/src/features/auth/AdminSignInPage.tsx
 M apps/frontend/src/features/auth/AdminSignUpPage.tsx
 M apps/frontend/src/features/auth/SignInPage.tsx
 M apps/frontend/src/features/auth/SignUpPage.tsx
 M apps/frontend/src/features/cart/CartPage.test.tsx
 M apps/frontend/src/features/cart/CartPage.tsx
 M apps/frontend/src/features/cart/cartFlows.test.tsx
 M apps/frontend/src/features/catalog/CatalogSection.tsx
 M apps/frontend/src/features/catalog/ProductDetailPage.tsx
 M apps/frontend/src/features/catalog/catalogFlows.test.tsx
 M apps/frontend/src/features/chatbot/ChatProductCard.tsx
 M apps/frontend/src/features/chatbot/ChatWidget.test.tsx
 M apps/frontend/src/features/chatbot/ChatWidget.tsx
 M apps/frontend/src/features/checkout/CheckoutPage.tsx
 M apps/frontend/src/features/checkout/PaymentMethodForm.tsx
 M apps/frontend/src/features/checkout/paymentFlows.test.tsx
 M apps/frontend/src/features/legal/LegalDocumentPage.tsx
 M apps/frontend/src/features/legal/legalFlows.test.tsx
 M apps/frontend/src/features/orders/OrderResultPage.tsx
 M apps/frontend/src/features/orders/OrdersListPage.tsx
 M apps/frontend/src/features/orders/api.ts
 M apps/frontend/src/features/orders/customerOrders.test.tsx
 M apps/frontend/src/index.css
 M apps/frontend/src/shared/api/client.test.ts
 M apps/frontend/src/shared/api/client.ts
 M apps/frontend/src/shared/lib/env.ts
 M apps/frontend/src/shared/ui/BrandLogo.tsx
 M apps/frontend/src/shared/ui/Feedback.tsx
 M apps/frontend/src/vite-env.d.ts
?? apps/frontend/src/app/layouts/StoreLayout.test.tsx
?? apps/frontend/src/features/checkout/accessibility.test.tsx
?? apps/frontend/src/shared/ui/contrast.test.ts
?? apps/frontend/src/shared/ui/useFieldErrors.tsx
?? docs/sprint4-frontend-accesibilidad-marca.md
```

HEAD sigue siendo el commit base. No hubo commit, push, PR, merge ni rebase.
