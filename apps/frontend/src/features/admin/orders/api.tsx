import { useAuth, useUser } from "@clerk/react";
import { useEffect, type ReactNode } from "react";
import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/shared/api/client";
import { useApi } from "@/shared/api/useApi";
import { isFinalOrderStatus, type OrderStatusCode } from "@/features/orders/types";
import type { AdminOrderDetail, AdminOrdersPage, ManualOrderStatus } from "./types";

export const ADMIN_ORDERS_INTERVAL = 15_000;
export const ORDERS_PAGE_SIZE = 20;

function useOrderAccess() {
  const { userId, sessionId, isLoaded, isSignedIn } = useAuth();
  const { user, isLoaded: userLoaded } = useUser();
  return {
    key: ["admin-orders", userId, sessionId] as const,
    allowed: Boolean(
      isLoaded && userLoaded && isSignedIn && userId && user?.publicMetadata.role === "admin",
    ),
  };
}

/** Cancela lecturas en vuelo y retira datos privados al salir o cambiar de sesión/rol. */
export function OrderSessionProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const { userId, sessionId, isSignedIn } = useAuth();
  const { user } = useUser();
  const role = user?.publicMetadata.role;
  useEffect(() => {
    const queryKey = ["admin-orders", userId, sessionId];
    return () => {
      void client.cancelQueries({ queryKey });
      client.removeQueries({ queryKey });
    };
  }, [client, userId, sessionId, isSignedIn, role]);
  return children;
}

function retryOrderQuery(attempt: number, error: Error) {
  return !(error instanceof ApiError && error.status >= 400 && error.status < 500) && attempt < 1;
}

export function useAdminOrders(page: number, status: OrderStatusCode | "") {
  const api = useApi();
  const { key, allowed } = useOrderAccess();
  const params = new URLSearchParams({ page: String(page), page_size: String(ORDERS_PAGE_SIZE) });
  if (status) params.set("status", status);
  const query = useQuery({
    queryKey: [...key, "list", page, status],
    queryFn: ({ signal }) => api<AdminOrdersPage>(`/admin/orders?${params}`, { signal }),
    enabled: allowed,
    retry: retryOrderQuery,
    refetchInterval: ADMIN_ORDERS_INTERVAL,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: "always",
  });
  return { ...query, allowed };
}

export const adminOrderPath = (number: string) => `/admin/orders/${encodeURIComponent(number)}`;

export function useAdminOrder(number: string) {
  const api = useApi();
  const { key, allowed } = useOrderAccess();
  const updating = useIsMutating({ mutationKey: key }) > 0;
  const query = useQuery({
    queryKey: [...key, "detail", number],
    queryFn: ({ signal }) => api<AdminOrderDetail>(adminOrderPath(number), { signal }),
    enabled: allowed && Boolean(number) && !updating,
    retry: retryOrderQuery,
    // Un pedido cancelado o entregado ya no admite cambios: se deja de consultar.
    refetchInterval: (query) =>
      isFinalOrderStatus(query.state.data?.status) ? false : ADMIN_ORDERS_INTERVAL,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: (query) =>
      isFinalOrderStatus(query.state.data?.status) ? false : "always",
  });
  return { ...query, allowed };
}

export function useUpdateAdminOrder(number: string) {
  const api = useApi();
  const client = useQueryClient();
  const { key, allowed } = useOrderAccess();
  return useMutation({
    mutationKey: key,
    mutationFn: ({ status, note }: { status: ManualOrderStatus; note: string }) => {
      if (!allowed) throw new ApiError(403, "permission_denied", "No tienes permisos.");
      return api<AdminOrderDetail>(`${adminOrderPath(number)}/status`, {
        method: "PATCH",
        json: { status, ...(note.trim() ? { note: note.trim() } : {}) },
      });
    },
    retry: false,
    onMutate: async () => {
      await client.cancelQueries({ queryKey: key });
    },
    onSuccess: async (order) => {
      // Una respuesta tardía de otra sesión nunca se guarda de nuevo en la caché.
      if (!client.getQueryState([...key, "detail", number])) return;
      client.setQueryData([...key, "detail", number], order);
      await client.invalidateQueries({ queryKey: [...key, "list"] });
    },
    onError: async () => {
      await client.invalidateQueries({ queryKey: [...key, "detail", number] });
    },
  });
}
