import type { OrderStatusCode } from "@/features/orders/types";
import { ApiError } from "@/shared/api/client";
import type { ManualOrderStatus } from "./types";

export const orderStatusLabels: Record<OrderStatusCode, string> = {
  pending_payment: "Pendiente de Pago",
  payment_approved: "Pago aprobado",
  payment_rejected: "Pago rechazado",
  in_preparation: "En preparación",
  shipped: "Enviado",
  delivered: "Entregado",
  cancelled: "Cancelado",
};
export const nextOrderStatus: Partial<Record<OrderStatusCode, ManualOrderStatus>> = {
  payment_approved: "in_preparation",
  in_preparation: "shipped",
  shipped: "delivered",
};
const dateFormatter = new Intl.DateTimeFormat("es-CO", {
  dateStyle: "medium",
  timeStyle: "medium",
  timeZone: "America/Bogota",
});
export function OrderDate({ value }: { value: string }) {
  return <time dateTime={value}>{dateFormatter.format(new Date(value))}</time>;
}
export function orderErrorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401)
      return "Tu sesión venció. Ingresa nuevamente para consultar los pedidos.";
    if (error.status === 403) return "No tienes permisos para administrar pedidos.";
    if (error.status === 404) return "Pedido no encontrado";
    if (error.code === "invalid_status_transition")
      return "El estado del pedido cambió o la transición no está permitida. Consulta el estado actualizado antes de continuar.";
    if (error.status === 400)
      return "No se pudo cambiar el estado. Revisa la nota y el estado actual del pedido.";
  }
  return "No se pudo completar la solicitud. Revisa tu conexión e intenta de nuevo.";
}
export function OrderQueryFeedback({
  pending,
  error,
  retry,
}: {
  pending: boolean;
  error: unknown;
  retry: () => unknown;
}) {
  if (pending) return <p role="status">Cargando pedidos…</p>;
  if (!error) return null;
  return (
    <div className="space-y-3">
      <p role="alert" className="notice notice-error">
        {orderErrorMessage(error)}
      </p>
      <button className="btn-secondary" onClick={() => void retry()}>
        Reintentar
      </button>
    </div>
  );
}
