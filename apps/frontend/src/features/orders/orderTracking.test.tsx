import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { focusManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { OrderResultPage } from "./OrderResultPage";
import { orderKeys, useCustomerOrders, useCustomerOrder } from "./api";
import type { OrderDetail } from "./types";

const { api, session } = vi.hoisted(() => ({
  api: vi.fn(),
  session: { userId: "customer-1", sessionId: "session-1", isLoaded: true, isSignedIn: true },
}));
vi.mock("@/shared/api/useApi", () => ({ useApi: () => api }));
vi.mock("@clerk/react", () => ({ useAuth: () => session }));
vi.mock("@/features/checkout/PaymentMethodForm", () => ({
  PaymentMethodForm: () => <p>Formulario de pago</p>,
}));
const base: OrderDetail = {
  order_number: "RM-1",
  status: "payment_approved",
  status_label: "Pago aprobado",
  subtotal: "50000",
  shipping_cost: "5000",
  total: "55000",
  municipality: "Cali",
  address_line: "Calle de prueba",
  recipient_name: "Cliente",
  phone: "3000000000",
  can_cancel: false,
  created_at: "2026-12-05T12:00:00Z",
  updated_at: "2026-12-05T12:00:00Z",
  payment_expires_at: "2026-12-05T12:30:00Z",
  items: [],
  status_history: [],
};
let current: OrderDetail;
let client: QueryClient;
function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
beforeEach(() => {
  Object.assign(session, {
    userId: "customer-1",
    sessionId: "session-1",
    isLoaded: true,
    isSignedIn: true,
  });
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  current = { ...base };
  focusManager.setFocused(true);
  api.mockReset();
  api.mockImplementation(async (path: string) => {
    if (path.endsWith("/payments/sync"))
      return { order: current, payment: { status: "approved", status_label: "Aprobado" } };
    if (path === "/orders") return [current];
    return current;
  });
});
afterEach(() => {
  client.clear();
  vi.useRealTimers();
  focusManager.setFocused(undefined);
});

it("el cliente ve cambios administrativos por GET a los 15 segundos sin POST periódicos", async () => {
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/pedidos/RM-1"]}>
        <Routes>
          <Route path="/pedidos/:numero" element={<OrderResultPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByText("Estado: Pago aprobado");
  await waitFor(() => expect(api.mock.calls.some(([path]) => path === "/orders/RM-1")).toBe(true));
  current = { ...base, status: "in_preparation", status_label: "En preparación" };
  await act(async () => {
    vi.advanceTimersByTime(15_000);
  });
  await screen.findByText("Estado: En preparación");
  expect(api.mock.calls.filter(([, options]) => options?.method === "POST")).toHaveLength(0);
  expect(api.mock.calls.filter(([path]) => path === "/orders/RM-1")).toHaveLength(2);
});

it("un refresco manual GET actualiza el estado sin consultar pagos de un pedido aprobado", async () => {
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/pedidos/RM-1"]}>
        <Routes>
          <Route path="/pedidos/:numero" element={<OrderResultPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await waitFor(() =>
    expect(client.getQueryData(orderKeys.detail("customer-1", "RM-1"))).toBeDefined(),
  );
  current = { ...base, status: "shipped", status_label: "Enviado" };
  fireEvent.click(screen.getByRole("button", { name: "Actualizar estado" }));
  await screen.findByText("Estado: Enviado");
  expect(api.mock.calls.some(([path]) => path.includes("payments/sync"))).toBe(false);
});

it("el listado del cliente consulta GET cada 15 segundos y pausa en segundo plano", async () => {
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
  function CustomerList() {
    const { data } = useCustomerOrders();
    return <p>{data?.[0]?.status}</p>;
  }
  render(<CustomerList />, { wrapper });
  await screen.findByText("payment_approved");
  current = { ...base, status: "shipped", status_label: "Enviado" };
  await act(async () => {
    vi.advanceTimersByTime(15_000);
  });
  await screen.findByText("shipped");
  act(() => focusManager.setFocused(false));
  const calls = api.mock.calls.length;
  await act(async () => {
    vi.advanceTimersByTime(45_000);
  });
  expect(api).toHaveBeenCalledTimes(calls);
  expect(api.mock.calls.every(([path, options]) => path === "/orders" && !options?.method)).toBe(
    true,
  );
});

it("separa el seguimiento por usuario y no muestra el pedido de otra cuenta", async () => {
  const hook = renderHook(() => useCustomerOrder("RM-1"), { wrapper });
  await waitFor(() => expect(hook.result.current.data?.order_number).toBe("RM-1"));
  Object.assign(session, { userId: "customer-2", sessionId: "session-2", isSignedIn: false });
  hook.rerender();
  expect(hook.result.current.data).toBeUndefined();
  expect(api).toHaveBeenCalledTimes(1);
});

it("el seguimiento periódico no repite la sincronización de un pago consultado", async () => {
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
  current = {
    ...base,
    status: "pending_payment",
    status_label: "Pendiente de Pago",
    can_cancel: true,
  };
  api.mockImplementation(async (path: string) => {
    if (path.endsWith("/payments/sync")) {
      return { order: current, payment: { status: "processing", status_label: "En proceso" } };
    }
    if (path === "/orders") return [current];
    return current;
  });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/pedidos/RM-1"]}>
        <Routes>
          <Route path="/pedidos/:numero" element={<OrderResultPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByText("Estado: Pendiente de Pago");
  expect(api.mock.calls.some(([path]) => path.includes("payments/sync"))).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Consultar pago y opciones de pago" }));
  await screen.findByText("Pago en proceso de validación");
  for (let i = 0; i < 3; i++) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(15_000);
    });
  }
  expect(api.mock.calls.filter(([path]) => path === "/orders/RM-1").length).toBeGreaterThanOrEqual(
    4,
  );
  expect(api.mock.calls.filter(([path]) => path.includes("payments/sync"))).toHaveLength(1);
  expect(screen.getByText("Estado: Pendiente de Pago")).toBeInTheDocument();
});

it("un cambio administrativo refresca también el historial del cliente sin otra consulta", async () => {
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/pedidos/RM-1"]}>
        <Routes>
          <Route path="/pedidos/:numero" element={<OrderResultPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByText("Estado: Pago aprobado");
  current = {
    ...base,
    status: "in_preparation",
    status_label: "En preparación",
    status_history: [
      {
        id: 1,
        from_status: "payment_approved",
        from_status_label: "Pago aprobado",
        to_status: "in_preparation",
        to_status_label: "En preparación",
        is_automatic: false,
        note: "Preparación iniciada",
        created_at: "2026-12-05T12:01:00Z",
      },
    ],
  };
  await act(async () => {
    await vi.advanceTimersByTimeAsync(15_000);
  });
  await screen.findByText("Estado: En preparación");
  expect(screen.getByText("Preparación iniciada", { exact: false })).toBeInTheDocument();
  expect(
    api.mock.calls.some(([path]) => path.endsWith("/history") || path.includes("payments/sync")),
  ).toBe(false);
});

function CustomerDetail() {
  const { data } = useCustomerOrder("RM-1");
  return <p>{data?.status}</p>;
}

function CustomerListStatuses() {
  const { data } = useCustomerOrders();
  return <p>{data?.map((order) => order.status).join(",")}</p>;
}

it.each([
  ["cancelled", "Cancelado"],
  ["delivered", "Entregado"],
] as const)("deja de consultar el detalle cuando el pedido queda %s", async (status, label) => {
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
  render(<CustomerDetail />, { wrapper });
  await screen.findByText("payment_approved");
  current = { ...base, status, status_label: label };
  await act(async () => {
    await vi.advanceTimersByTimeAsync(15_000);
  });
  await screen.findByText(status);
  const detailCalls = () => api.mock.calls.filter(([path]) => path === "/orders/RM-1").length;
  const calls = detailCalls();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(60_000);
  });
  act(() => focusManager.setFocused(false));
  act(() => focusManager.setFocused(true));
  expect(detailCalls()).toBe(calls);
});

it("el listado deja de consultar cuando todos los pedidos están cerrados", async () => {
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
  current = { ...base, status: "cancelled", status_label: "Cancelado" };
  render(<CustomerListStatuses />, { wrapper });
  await screen.findByText("cancelled");
  const calls = api.mock.calls.length;
  await act(async () => {
    await vi.advanceTimersByTimeAsync(60_000);
  });
  expect(api).toHaveBeenCalledTimes(calls);
});
