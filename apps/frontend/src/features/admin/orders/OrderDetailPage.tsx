import { useRef, useState } from "react";
import { AlertDialog } from "radix-ui";
import { Link, useParams } from "react-router";
import { formatCOP } from "@/shared/lib/formatCOP";
import { SuccessNotice } from "@/shared/ui/Feedback";
import { isFinalOrderStatus } from "@/features/orders/types";
import { useAdminOrder, useUpdateAdminOrder } from "./api";
import {
  nextOrderStatus,
  OrderDate,
  orderErrorMessage,
  OrderQueryFeedback,
  orderStatusLabels,
} from "./presentation";
import type { AdminOrderDetail } from "./types";

export function OrderDetailPage() {
  const { numero = "" } = useParams();
  // Un pedido distinto siempre empieza con su propio formulario y diálogo.
  return <OrderDetail key={numero} number={numero} />;
}

function OrderDetail({ number }: { number: string }) {
  const query = useAdminOrder(number);
  const update = useUpdateAdminOrder(number);
  const order = query.allowed && !query.error ? query.data : undefined;
  const [note, setNote] = useState("");
  const [confirmFrom, setConfirmFrom] = useState<AdminOrderDetail["status"] | null>(null);
  const [message, setMessage] = useState("");
  const [success, setSuccess] = useState("");
  const [recovering, setRecovering] = useState(false);
  const sending = useRef(false);
  const target = order ? nextOrderStatus[order.status] : undefined;
  const busy = update.isPending || recovering;
  const canConfirm = Boolean(target && confirmFrom === order?.status && !query.isFetching && !busy);

  async function confirm() {
    if (!canConfirm || !target || sending.current || note.length > 255) return;
    sending.current = true;
    setMessage("");
    setSuccess("");
    try {
      const result = await update.mutateAsync({ status: target, note });
      setSuccess(`Estado actualizado a ${result.status_label}.`);
      setNote("");
    } catch (error) {
      setMessage(orderErrorMessage(error));
      // Incluso ante una pérdida de red, se consulta el resultado real antes de otro intento.
      setRecovering(true);
      await query.refetch();
    } finally {
      setConfirmFrom(null);
      setRecovering(false);
      sending.current = false;
    }
  }

  if (!query.allowed) return <p role="alert">No tienes permisos para administrar pedidos.</p>;

  return (
    <div className="space-y-6">
      <header className="page-heading">
        <div>
          <p className="eyebrow">Ventas · Administración</p>
          <h1>Pedido {number}</h1>
        </div>
        <div className="flex flex-wrap gap-3">
          <Link to="/admin/pedidos" className="btn-secondary">
            Volver a pedidos
          </Link>
          <button
            className="btn-secondary"
            disabled={query.isFetching || busy}
            onClick={() => void query.refetch()}
          >
            Actualizar pedido
          </button>
        </div>
      </header>
      <OrderQueryFeedback pending={query.isPending} error={query.error} retry={query.refetch} />
      {message && (
        <p role="alert" className="notice notice-error">
          {message}
        </p>
      )}
      {success && <SuccessNotice>{success}</SuccessNotice>}
      {order && (
        <>
          <section className="panel space-y-3" aria-label="Estado del pedido">
            <h2>Estado actual: {order.status_label}</h2>
            <p>
              Creado: <OrderDate value={order.created_at} />
            </p>
            <p className="muted text-sm">
              Último cambio: <OrderDate value={order.updated_at} />. Horas de Colombia.{" "}
              {isFinalOrderStatus(order.status)
                ? "El pedido está cerrado y ya no se actualiza automáticamente."
                : "Actualización automática cada 15 segundos en esta pestaña activa."}
            </p>
            {target ? (
              <div className="space-y-3">
                <label className="field max-w-xl">
                  Nota (opcional)
                  <textarea
                    value={note}
                    maxLength={255}
                    disabled={busy}
                    onChange={(event) => setNote(event.target.value)}
                    aria-describedby="order-note-limit"
                  />
                </label>
                <p id="order-note-limit" className="muted text-sm">
                  {note.length}/255 caracteres
                </p>
                <AlertDialog.Root
                  open={confirmFrom !== null}
                  onOpenChange={(open) => {
                    if (!busy) setConfirmFrom(open ? order.status : null);
                  }}
                >
                  <AlertDialog.Trigger asChild>
                    <button className="btn-primary" disabled={busy || query.isFetching}>
                      Pasar a {orderStatusLabels[target]}
                    </button>
                  </AlertDialog.Trigger>
                  <AlertDialog.Portal>
                    <AlertDialog.Overlay className="fixed inset-0 z-50 bg-black/50" />
                    <AlertDialog.Content className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 rounded border border-border bg-background p-6 shadow-lg space-y-4">
                      <AlertDialog.Title className="text-lg font-semibold">
                        Confirmar cambio de estado
                      </AlertDialog.Title>
                      <AlertDialog.Description>
                        {confirmFrom === order.status
                          ? `¿Cambiar el pedido ${number} de ${order.status_label} a ${orderStatusLabels[target]}? El cliente podrá consultar el nuevo estado.`
                          : "El estado cambió mientras confirmabas. Cancela y revisa el pedido actualizado."}
                      </AlertDialog.Description>
                      {note.trim() && <p className="break-words">Nota: {note.trim()}</p>}
                      <div className="flex flex-wrap justify-end gap-3">
                        <AlertDialog.Cancel asChild>
                          <button className="btn-secondary" disabled={busy}>
                            Cancelar
                          </button>
                        </AlertDialog.Cancel>
                        <button
                          className="btn-primary"
                          disabled={!canConfirm}
                          onClick={() => void confirm()}
                        >
                          {busy ? "Guardando…" : "Confirmar cambio"}
                        </button>
                      </div>
                    </AlertDialog.Content>
                  </AlertDialog.Portal>
                </AlertDialog.Root>
              </div>
            ) : (
              <p className="muted">Este estado no permite cambios manuales.</p>
            )}
          </section>
          <div className="grid gap-6 md:grid-cols-2">
            <section className="panel space-y-3" aria-labelledby="order-customer">
              <h2 id="order-customer">Cliente</h2>
              <p>{order.customer.full_name || order.customer.email}</p>
              <p className="break-words">{order.customer.email}</p>
            </section>
            <section className="panel space-y-3" aria-labelledby="order-delivery">
              <h2 id="order-delivery">Entrega</h2>
              <dl className="space-y-2">
                <div>
                  <dt className="muted">Recibe</dt>
                  <dd>{order.recipient_name}</dd>
                </div>
                <div>
                  <dt className="muted">Teléfono de contacto</dt>
                  <dd>{order.phone}</dd>
                </div>
                <div>
                  <dt className="muted">Municipio</dt>
                  <dd>{order.municipality}</dd>
                </div>
                <div>
                  <dt className="muted">Dirección de entrega</dt>
                  <dd className="break-words">{order.address_line}</dd>
                </div>
              </dl>
            </section>
          </div>
          <section className="panel space-y-4" aria-labelledby="order-products">
            <h2 id="order-products">Productos</h2>
            <ul aria-label="Variantes del pedido" className="divide-y divide-border">
              {order.items.map((item) => (
                <li key={item.id} className="grid gap-3 py-4 sm:grid-cols-2">
                  <div>
                    <h3 className="font-semibold">{item.product_name}</h3>
                    <p>
                      Color: {item.color} · Talla: {item.size}
                    </p>
                  </div>
                  <dl>
                    <div>
                      <dt className="inline">Cantidad: </dt>
                      <dd className="inline">{item.quantity}</dd>
                    </div>
                    <div>
                      <dt className="inline">Precio unitario: </dt>
                      <dd className="inline">{formatCOP(Number(item.unit_price))}</dd>
                    </div>
                    <div>
                      <dt className="inline">Subtotal: </dt>
                      <dd className="inline">{formatCOP(Number(item.subtotal))}</dd>
                    </div>
                  </dl>
                </li>
              ))}
            </ul>
            <dl className="ml-auto max-w-sm space-y-2 border-t border-border pt-4">
              <div className="flex justify-between gap-3">
                <dt>Subtotal</dt>
                <dd>{formatCOP(Number(order.subtotal))}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt>Costo de envío</dt>
                <dd>{formatCOP(Number(order.shipping_cost))}</dd>
              </div>
              <div className="flex justify-between gap-3 font-semibold">
                <dt>Total del pedido</dt>
                <dd>{formatCOP(Number(order.total))}</dd>
              </div>
            </dl>
          </section>
          <section className="panel space-y-4" aria-labelledby="order-history">
            <h2 id="order-history">Historial de estados</h2>
            {!order.status_history.length && <p className="muted">No hay cambios registrados.</p>}
            <ol aria-label="Historial del pedido" className="space-y-3">
              {[...order.status_history]
                .sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at) || a.id - b.id)
                .map((entry) => (
                  <li key={entry.id} className="rounded border border-border p-4 space-y-2">
                    <p className="font-semibold">
                      {entry.from_status_label || "Creación del pedido"} → {entry.to_status_label}
                    </p>
                    <p className="muted text-sm">
                      <OrderDate value={entry.created_at} />
                    </p>
                    <p>Origen: {entry.origin}</p>
                    {entry.note && <p className="whitespace-pre-wrap break-words">{entry.note}</p>}
                  </li>
                ))}
            </ol>
          </section>
        </>
      )}
    </div>
  );
}
