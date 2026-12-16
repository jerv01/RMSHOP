import { useAuth } from "@clerk/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/shared/api/client";
import { useApi } from "@/shared/api/useApi";
import type {
  CheckoutInput,
  OrderDetail,
  OrderSummary,
  OrderStatusHistoryEntry,
  PaymentInfo,
  PaymentResult,
  PseBank,
  StartPaymentInput,
} from "./types";
import { isFinalOrderStatus } from "./types";

/** Cada cuánto se refresca el estado de los pedidos abiertos mientras la pestaña está visible. */
export const ORDER_REFRESH_INTERVAL = 15_000;

/** Traduce cualquier código de error de checkout/pagos a un mensaje claro en español. */
export function formatPaymentErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (
      error.status >= 500 &&
      !["payment_gateway_unavailable", "payment_gateway_not_configured"].includes(error.code)
    )
      return "No se pudo procesar la solicitud. Intenta de nuevo.";
    switch (error.code) {
      case "only_debit_allowed":
        return "Solo se aceptan tarjetas débito. Intenta con una tarjeta débito Visa o Mastercard.";
      case "payment_already_in_progress":
        return "Este pedido ya tiene un pago en curso o aprobado. No se generó un segundo cobro.";
      case "payment_window_expired":
        return "El tiempo de 30 minutos para pagar este pedido terminó. Vuelve a hacer tu pedido.";
      case "order_not_payable":
        return error.message || "Este pedido ya no se puede pagar.";
      case "payment_gateway_unavailable":
        return "No pudimos comunicarnos con el servicio de pagos. Tu pedido sigue Pendiente de Pago; intenta de nuevo en unos minutos.";
      case "payment_gateway_not_configured":
        return "Los pagos en línea no están disponibles en este momento. Intenta más tarde.";
      case "payment_request_invalid":
        return "No pudimos procesar los datos del pago. Revísalos e intenta de nuevo.";
      case "municipality_not_covered":
        return "Solo enviamos a Cali, Palmira, Jamundí y Yumbo.";
      case "empty_cart":
        return "Tu carrito está vacío. Agrega productos antes de pagar.";
      case "out_of_stock":
      case "reservation_expired":
        return (
          error.message ||
          "Una o más reservas de tu carrito expiraron o ya no tienen stock disponible."
        );
      case "network_error":
        return "No pudimos conectar con el servidor. Revisa tu conexión e intenta de nuevo.";
      default:
        return error.message || "No se pudo procesar la solicitud. Intenta de nuevo.";
    }
  }
  return "Ocurrió un error inesperado al procesar el pago. Intenta de nuevo.";
}

/** Sanea notas internas de MercadoPago en el historial para no exponer códigos técnicos en inglés. */
export function sanitizeHistoryNote(note: string): string {
  const trimmed = (note ?? "").trim();
  if (!trimmed) return "";
  if (/^MercadoPago:/i.test(trimmed)) {
    const lower = trimmed.toLowerCase();
    if (lower.includes("processed") || lower.includes("accredited")) {
      return "Confirmación recibida de la pasarela de pagos.";
    }
    if (
      lower.includes("failed") ||
      lower.includes("rejected") ||
      lower.includes("canceled") ||
      lower.includes("cancelled") ||
      lower.includes("expired")
    ) {
      return "Pago rechazado por la entidad financiera o la pasarela.";
    }
    return "Actualización recibida de la pasarela de pagos.";
  }
  return trimmed;
}

/** Determina la causa de cancelación del pedido para diferenciar el rechazo del pago del vencimiento a los 30 min. */
export function getCancellationReason(
  order: OrderDetail,
  payment: PaymentInfo | null,
): "voluntary" | "rejected" | "timeout" | "other" {
  const history = order.status_history ?? [];
  const cancellation = [...history].reverse().find((entry) => entry.to_status === "cancelled");
  if (
    cancellation &&
    !cancellation.is_automatic &&
    /cancelado por el cliente/i.test(cancellation.note)
  )
    return "voluntary";
  const hasRejectedStep = history.some(
    (entry) =>
      entry.to_status === "payment_rejected" ||
      entry.to_status_label.toLowerCase().includes("rechazado") ||
      entry.note.toLowerCase().includes("pago rechazado"),
  );
  if (hasRejectedStep || payment?.status === "rejected") {
    return "rejected";
  }
  const hasTimeoutNote = history.some(
    (entry) =>
      entry.note.toLowerCase().includes("30 minutos") ||
      entry.note.toLowerCase().includes("sin respuesta"),
  );
  if (hasTimeoutNote) {
    return "timeout";
  }
  return "other";
}

export function usePseBanks(enabled = true) {
  const api = useApi();
  return useQuery({
    queryKey: ["pse-banks"],
    queryFn: () => api<PseBank[]>("/payments/pse-banks"),
    enabled,
    staleTime: 30 * 60 * 1000,
  });
}

export function useCreateCheckoutOrder() {
  const api = useApi();
  const client = useQueryClient();
  const { userId } = useAuth();
  return useMutation({
    onMutate: () => userId,
    mutationFn: (input: CheckoutInput) =>
      api<OrderDetail>("/checkout", { method: "POST", json: input }),
    onSuccess: (order, _input, ownerId) => {
      cacheOrder(client, ownerId, order);
      client.setQueryData<PaymentResult>(orderKeys.payment(ownerId, order.order_number), {
        order,
        payment: null,
      });
      void client.invalidateQueries({ queryKey: ["cart"] });
      void client.invalidateQueries({ queryKey: ["orders"] });
      void client.invalidateQueries({ queryKey: ["catalog"] });
    },
  });
}

export function useStartOrderPayment() {
  const api = useApi();
  const client = useQueryClient();
  const { userId } = useAuth();
  return useMutation({
    onMutate: () => userId,
    // La clave de idempotencia la genera el backend por intento (Payment.idempotency_key).
    mutationFn: ({ orderNumber, payload }: { orderNumber: string; payload: StartPaymentInput }) =>
      api<PaymentResult>(`/orders/${encodeURIComponent(orderNumber)}/payments`, {
        method: "POST",
        json: payload,
      }),
    onSuccess: (result, _input, ownerId) => {
      cacheOrder(client, ownerId, result.order);
      client.setQueryData<PaymentResult>(
        orderKeys.payment(ownerId, result.order.order_number),
        result,
      );
      void client.invalidateQueries({ queryKey: ["orders"] });
      void client.invalidateQueries({ queryKey: ["catalog"] });
    },
  });
}

// Todas las respuestas privadas quedan aisladas por la identidad de Clerk.
export const orderKeys = {
  list: (userId: string | null | undefined) => ["orders", userId] as const,
  detail: (userId: string | null | undefined, number: string) => ["order", userId, number] as const,
  history: (userId: string | null | undefined, number: string) =>
    ["order-history", userId, number] as const,
  payment: (userId: string | null | undefined, number: string) =>
    ["order-payment", userId, number] as const,
};

function cacheOrder(
  client: ReturnType<typeof useQueryClient>,
  userId: string | null | undefined,
  order: OrderDetail,
) {
  client.setQueryData(orderKeys.detail(userId, order.order_number), order);
  client.setQueryData(orderKeys.history(userId, order.order_number), order.status_history);
  void client.invalidateQueries({ queryKey: orderKeys.list(userId) });
}

export function formatOrderError(error: unknown): Error | null {
  if (!error) return null;
  if (error instanceof ApiError) {
    if (error.status === 401)
      return new Error("Tu sesión no es válida. Ingresa nuevamente para consultar tus pedidos.");
    if (error.status === 404)
      return new Error("No encontramos este pedido o no tienes acceso a él.");
    if (error.status === 409)
      return new Error(
        "Este pedido ya no se puede cancelar. Estamos consultando su estado actual.",
      );
  }
  return error instanceof Error
    ? error
    : new Error("No se pudo completar la operación. Intenta de nuevo.");
}

export function useSyncOrderPayment(orderNumber: string, enabled = false) {
  const api = useApi();
  const client = useQueryClient();
  const { isLoaded, isSignedIn, userId } = useAuth();
  return useQuery({
    queryKey: orderKeys.payment(userId, orderNumber),
    queryFn: async ({ signal }) => {
      const result = await api<PaymentResult>(
        `/orders/${encodeURIComponent(orderNumber)}/payments/sync`,
        { method: "POST", signal },
      );
      signal.throwIfAborted();
      cacheOrder(client, userId, result.order);
      return result;
    },
    enabled: enabled && isLoaded && Boolean(isSignedIn && userId && orderNumber),
    staleTime: 2_000,
    gcTime: 0,
  });
}

export function useCustomerOrders() {
  const api = useApi();
  const { isLoaded, isSignedIn, userId } = useAuth();
  return useQuery({
    queryKey: orderKeys.list(userId),
    queryFn: ({ signal }) => api<OrderSummary[]>("/orders", { signal, cache: "no-store" }),
    enabled: isLoaded && Boolean(isSignedIn && userId),
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: "always",
    refetchOnWindowFocus: true,
    // Si todos los pedidos están cerrados, ninguno puede cambiar: no hace falta seguir consultando.
    refetchInterval: (query) =>
      query.state.data?.every((order) => isFinalOrderStatus(order.status))
        ? false
        : ORDER_REFRESH_INTERVAL,
    refetchIntervalInBackground: false,
  });
}

export function useCustomerOrder(orderNumber: string) {
  const api = useApi();
  const client = useQueryClient();
  const { isLoaded, isSignedIn, userId } = useAuth();
  return useQuery({
    queryKey: orderKeys.detail(userId, orderNumber),
    queryFn: async ({ signal }) => {
      const order = await api<OrderDetail>(`/orders/${encodeURIComponent(orderNumber)}`, {
        signal,
        cache: "no-store",
      });
      signal.throwIfAborted();
      client.setQueryData(orderKeys.history(userId, orderNumber), order.status_history);
      void client.invalidateQueries({ queryKey: orderKeys.list(userId) });
      return order;
    },
    enabled: isLoaded && Boolean(isSignedIn && userId && orderNumber),
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: "always",
    // Un pedido cancelado o entregado ya no cambia: se deja de consultar.
    refetchOnWindowFocus: (query) => !isFinalOrderStatus(query.state.data?.status),
    refetchInterval: (query) =>
      isFinalOrderStatus(query.state.data?.status) ? false : ORDER_REFRESH_INTERVAL,
    refetchIntervalInBackground: false,
  });
}

/** El detalle precarga el historial. Solo su actualización independiente necesita otro GET. */
export function useOrderHistory(orderNumber: string, enabled: boolean) {
  const api = useApi();
  const { isLoaded, isSignedIn, userId } = useAuth();
  return useQuery({
    queryKey: orderKeys.history(userId, orderNumber),
    queryFn: ({ signal }) =>
      api<OrderStatusHistoryEntry[]>(`/orders/${encodeURIComponent(orderNumber)}/history`, {
        signal,
        cache: "no-store",
      }),
    enabled: enabled && isLoaded && Boolean(isSignedIn && userId),
    staleTime: Infinity,
    gcTime: 0,
  });
}

export function useCancelOrder(orderNumber: string) {
  const api = useApi();
  const client = useQueryClient();
  const { userId } = useAuth();
  return useMutation({
    mutationFn: () =>
      api<OrderDetail>(`/orders/${encodeURIComponent(orderNumber)}/cancel`, {
        method: "POST",
        json: { confirmed: true },
      }),
    onMutate: async () => {
      // Una consulta iniciada antes de cancelar no debe sobrescribir la respuesta confirmada.
      await client.cancelQueries({ queryKey: orderKeys.detail(userId, orderNumber) });
      await client.cancelQueries({ queryKey: orderKeys.history(userId, orderNumber) });
      await client.cancelQueries({ queryKey: orderKeys.payment(userId, orderNumber) });
      return userId;
    },
    onSuccess: (order, _input, ownerId) => {
      cacheOrder(client, ownerId, order);
      client.removeQueries({ queryKey: orderKeys.payment(ownerId, orderNumber) });
      void client.invalidateQueries({ queryKey: ["catalog"] });
      void client.invalidateQueries({ queryKey: ["cart"] });
    },
    onError: async (error, _input, ownerId) => {
      if (error instanceof ApiError && [401, 404, 409].includes(error.status)) {
        // El servidor prevalece ante conflictos o pérdida del acceso al pedido.
        await client.invalidateQueries({ queryKey: orderKeys.detail(ownerId, orderNumber) });
        void client.invalidateQueries({ queryKey: orderKeys.list(ownerId) });
      }
    },
  });
}
