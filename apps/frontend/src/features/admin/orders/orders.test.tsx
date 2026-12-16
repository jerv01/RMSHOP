import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { focusManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { ApiError } from "@/shared/api/client";
import { RequireAdmin } from "@/features/auth/RequireAdmin";
import { formatCOP } from "@/shared/lib/formatCOP";
import { OrderSessionProvider } from "./api";
import { OrdersPage } from "./OrdersPage";
import { OrderDetailPage } from "./OrderDetailPage";
import { orderStatusLabels } from "./presentation";
import type { AdminOrderDetail, AdminOrdersPage, AdminOrderSummary } from "./types";

const { api, session } = vi.hoisted(() => ({
  api: vi.fn(),
  session: {
    userId: "admin-1" as string | null,
    sessionId: "session-1",
    role: "admin",
    isLoaded: true,
    isSignedIn: true,
  },
}));
vi.mock("@/shared/api/useApi", () => ({ useApi: () => api }));
vi.mock("@clerk/react", () => ({
  useAuth: () => session,
  useUser: () => ({ isLoaded: session.isLoaded, user: { publicMetadata: { role: session.role } } }),
  useClerk: () => ({ signOut: vi.fn() }),
}));

const customer = {
  id: 1,
  email: "ana@example.test",
  first_name: "Ana",
  last_name: "Pérez",
  full_name: "Ana Pérez",
};
const base: AdminOrderDetail = {
  order_number: "RM-000001",
  customer,
  created_at: "2026-12-05T02:00:00Z",
  updated_at: "2026-12-05T02:00:00Z",
  status: "payment_approved",
  status_label: "Pago aprobado",
  total: "155000",
  subtotal: "150000",
  shipping_cost: "5000",
  municipality: "Cali",
  address_line: "Calle 10 # 20-30",
  recipient_name: "María Destinataria",
  phone: "3001234567",
  payment_expires_at: "2026-12-05T02:30:00Z",
  items: [
    {
      id: 1,
      variant_id: 1,
      product_name: "Camiseta Oversize",
      color: "Negra",
      size: "S",
      quantity: 1,
      unit_price: "50000",
      subtotal: "50000",
    },
    {
      id: 2,
      variant_id: 2,
      product_name: "Camiseta Oversize",
      color: "Negra",
      size: "M",
      quantity: 2,
      unit_price: "50000",
      subtotal: "100000",
    },
  ],
  status_history: [
    {
      id: 2,
      from_status: "pending_payment",
      from_status_label: "Pendiente de Pago",
      to_status: "payment_approved",
      to_status_label: "Pago aprobado",
      is_automatic: true,
      origin: "Sistema",
      note: "Confirmación de pago",
      created_at: "2026-12-05T02:01:00Z",
    },
    {
      id: 1,
      from_status: "",
      from_status_label: "",
      to_status: "pending_payment",
      to_status_label: "Pendiente de Pago",
      is_automatic: false,
      origin: "Cliente",
      note: "Compra registrada",
      created_at: "2026-12-05T02:00:00Z",
    },
  ],
};

let current: AdminOrderDetail;
let rows: AdminOrderSummary[];
const clients: QueryClient[] = [];
function pageResponse(path: string): AdminOrdersPage {
  const params = new URL(path, "https://rmshop.test").searchParams;
  const page = Number(params.get("page") ?? 1);
  const status = params.get("status");
  const matches = rows.filter((row) => !status || row.status === status);
  return {
    count: matches.length,
    // La UI solo usa presencia de estos enlaces; nunca los consulta.
    next: matches.length > page * 20 ? "https://untrusted.test/steal?page=99" : null,
    previous: page > 1 ? "https://untrusted.test/steal" : null,
    results: matches.slice((page - 1) * 20, page * 20),
    message: matches.length ? null : "No hay pedidos",
  };
}
function mount(route = "/admin/pedidos", extra?: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retryDelay: 0 }, mutations: { retry: false } },
  });
  clients.push(client);
  const tree = () => (
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>
        <OrderSessionProvider>
          {extra}
          <Routes>
            <Route path="/admin/ingresar" element={<p>Ingreso administrativo</p>} />
            <Route element={<RequireAdmin />}>
              <Route path="/admin/pedidos" element={<OrdersPage />} />
              <Route path="/admin/pedidos/:numero" element={<OrderDetailPage />} />
            </Route>
          </Routes>
        </OrderSessionProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
  const view = render(tree());
  return { ...view, client, redraw: () => view.rerender(tree()) };
}
function patchCalls() {
  return api.mock.calls.filter(([, options]) => options?.method === "PATCH");
}
async function openChange() {
  fireEvent.click(await screen.findByRole("button", { name: /^Pasar a/ }));
  return screen.getByRole("alertdialog");
}

beforeEach(() => {
  Object.assign(session, {
    userId: "admin-1",
    sessionId: "session-1",
    role: "admin",
    isLoaded: true,
    isSignedIn: true,
  });
  current = structuredClone(base);
  rows = [
    current,
    {
      ...current,
      order_number: "RM-000002",
      customer: { ...customer, id: 2, full_name: "Luis Gómez", email: "luis@example.test" },
    },
  ];
  focusManager.setFocused(true);
  api.mockReset();
  api.mockImplementation(
    async (
      path: string,
      options?: { method?: string; json?: { status: AdminOrderDetail["status"]; note?: string } },
    ) => {
      if (options?.method === "PATCH" && options.json) {
        const next = options.json.status;
        current = {
          ...current,
          status: next,
          status_label: orderStatusLabels[next],
          updated_at: "2026-12-05T02:02:00Z",
          status_history: [
            ...current.status_history,
            {
              id: 3,
              from_status: current.status,
              from_status_label: current.status_label,
              to_status: next,
              to_status_label: orderStatusLabels[next],
              origin: "Administrador",
              is_automatic: false,
              note: options.json.note ?? "",
              created_at: "2026-12-05T02:02:00Z",
            },
          ],
        };
        rows = rows.map((row) => (row.order_number === current.order_number ? current : row));
        return current;
      }
      if (path.startsWith("/admin/orders?")) return pageResponse(path);
      return current;
    },
  );
});
afterEach(() => {
  clients.splice(0).forEach((client) => client.clear());
  focusManager.setFocused(undefined);
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("listado administrativo", () => {
  it("muestra todos los clientes, estado, moneda y fecha de Colombia y navega al detalle", async () => {
    mount();
    const list = await screen.findByRole("list", { name: "Pedidos de todos los clientes" });
    expect(within(list).getByText("Ana Pérez")).toBeInTheDocument();
    expect(within(list).getByText("Luis Gómez")).toBeInTheDocument();
    expect(within(list).getAllByText(formatCOP(155000).replace(/\s/g, " "))).toHaveLength(2);
    expect(within(list).getAllByText(/4\/12\/2026, 9:00:00/)).toHaveLength(2);
    fireEvent.click(screen.getByRole("link", { name: "Ver detalle de RM-000001" }));
    expect(await screen.findByRole("heading", { name: "Pedido RM-000001" })).toBeInTheDocument();
    expect(api.mock.calls.every(([path]) => path.startsWith("/admin/orders"))).toBe(true);
  });
  it.each(Object.entries(orderStatusLabels))("filtra %s en el servidor", async (status, label) => {
    rows = [{ ...base, status: status as AdminOrderDetail["status"], status_label: label }];
    mount();
    await screen.findByRole("list");
    fireEvent.change(screen.getByLabelText("Filtrar por estado"), { target: { value: status } });
    await waitFor(() =>
      expect(api).toHaveBeenCalledWith(
        `/admin/orders?page=1&page_size=20&status=${status}`,
        expect.objectContaining({ signal: expect.any(AbortSignal) }),
      ),
    );
    expect(await screen.findByText("1 pedidos en total con este estado.")).toBeInTheDocument();
  });
  it("muestra el vacío exacto", async () => {
    rows = [];
    mount();
    expect(await screen.findByText("No hay pedidos", { exact: true })).toBeInTheDocument();
  });
  it("permite quitar un filtro sin resultados", async () => {
    mount("/admin/pedidos?status=delivered");
    await screen.findByText("No hay pedidos con este estado.");
    fireEvent.click(screen.getByRole("button", { name: "Quitar filtro" }));
    expect(await screen.findByText("Luis Gómez")).toBeInTheDocument();
    expect(screen.getByLabelText("Filtrar por estado")).toHaveValue("");
  });
  it("recorre 45 pedidos sin pérdidas ni duplicados y conserva el filtro", async () => {
    rows = Array.from({ length: 45 }, (_, i) => ({ ...base, order_number: `RM-${i + 1}` }));
    mount("/admin/pedidos?status=payment_approved");
    const seen: string[] = [];
    for (const [page, length] of [
      [1, 20],
      [2, 20],
      [3, 5],
    ]) {
      await screen.findByText(`Página ${page} de 3`);
      const list = screen.getByRole("list", { name: "Pedidos de todos los clientes" });
      expect(within(list).getAllByRole("listitem")).toHaveLength(length);
      seen.push(
        ...within(list)
          .getAllByRole("heading")
          .map((node) => node.textContent!),
      );
      if (page < 3) fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
    }
    expect(new Set(seen).size).toBe(45);
    expect(screen.getByRole("button", { name: "Siguiente" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Anterior" }));
    await screen.findByText("Página 2 de 3");
    fireEvent.change(screen.getByLabelText("Filtrar por estado"), { target: { value: "shipped" } });
    await screen.findByText("No hay pedidos con este estado.");
    expect(api.mock.calls.at(-1)?.[0]).toBe("/admin/orders?page=1&page_size=20&status=shipped");
    expect(api.mock.calls.every(([path]) => path.startsWith("/admin/orders?"))).toBe(true);
  });
  it("maneja una página que dejó de existir", async () => {
    api.mockRejectedValueOnce(new ApiError(404, "not_found", "technical"));
    mount("/admin/pedidos?page=99&status=payment_approved");
    await screen.findByText("Esta página de pedidos ya no está disponible.");
    fireEvent.click(screen.getByRole("button", { name: "Volver a la primera página" }));
    await screen.findByText("Página 1 de 1");
    expect(screen.getByLabelText("Filtrar por estado")).toHaveValue("payment_approved");
  });
  it("normaliza parámetros inválidos sin consultar URLs ajenas", async () => {
    mount("/admin/pedidos?page=-2&status=__proto__");
    await screen.findByRole("list");
    expect(api.mock.calls[0][0]).toBe("/admin/orders?page=1&page_size=20");
  });
  it("presenta error de servidor sin detalles técnicos y permite reintentar", async () => {
    api.mockRejectedValueOnce(new ApiError(500, "internal_error", "SQL private"));
    api.mockRejectedValueOnce(new ApiError(500, "internal_error", "SQL private"));
    mount();
    await screen.findByRole("alert");
    expect(screen.queryByText(/SQL private/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    await screen.findByText("Luis Gómez");
  });
});

describe("detalle y seguridad", () => {
  it("muestra comprador, destinatario, variantes, cantidades, precios, totales e historial cronológico", async () => {
    mount("/admin/pedidos/RM-000001");
    await screen.findByRole("heading", { name: "Cliente" });
    for (const value of [
      customer.full_name,
      customer.email,
      base.recipient_name,
      base.phone,
      base.municipality,
      base.address_line,
    ])
      expect(screen.getByText(value)).toBeInTheDocument();
    const items = within(screen.getByRole("list", { name: "Variantes del pedido" })).getAllByRole(
      "listitem",
    );
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("Talla: S");
    expect(items[0]).toHaveTextContent("Cantidad: 1");
    expect(items[1]).toHaveTextContent("Talla: M");
    expect(items[1]).toHaveTextContent("Cantidad: 2");
    expect(items[1]).toHaveTextContent(formatCOP(100000).replace(/\s/g, " "));
    expect(screen.getByText(formatCOP(150000).replace(/\s/g, " "))).toBeInTheDocument();
    expect(screen.getByText(formatCOP(5000).replace(/\s/g, " "))).toBeInTheDocument();
    const history = within(screen.getByRole("list", { name: "Historial del pedido" })).getAllByRole(
      "listitem",
    );
    expect(history[0]).toHaveTextContent("Creación del pedido → Pendiente de Pago");
    expect(history[0]).toHaveTextContent("Origen: Cliente");
    expect(history[1]).toHaveTextContent("Origen: Sistema");
    expect(history[1]).toHaveTextContent("Confirmación de pago");
  });
  it("muestra Pedido no encontrado exacto y regreso", async () => {
    api.mockRejectedValueOnce(new ApiError(404, "not_found", "technical"));
    mount("/admin/pedidos/no-existe");
    expect(await screen.findByText("Pedido no encontrado", { exact: true })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver a pedidos" })).toHaveAttribute(
      "href",
      "/admin/pedidos",
    );
    expect(screen.queryByText(customer.email)).not.toBeInTheDocument();
  });
  it("muestra carga y recupera un error con reintento", async () => {
    api.mockRejectedValueOnce(new ApiError(0, "network_error", "network"));
    api.mockRejectedValueOnce(new ApiError(0, "network_error", "network"));
    mount("/admin/pedidos/RM-000001");
    expect(screen.getByText("Cargando pedidos…")).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "Reintentar" }));
    await screen.findByText(customer.email);
  });
  it.each(["/admin/pedidos", "/admin/pedidos/RM-000001"])(
    "rechaza clientes antes de consultar %s",
    async (route) => {
      session.role = "customer";
      mount(route);
      expect(screen.getByRole("heading", { name: "No tienes permisos" })).toBeInTheDocument();
      expect(api).not.toHaveBeenCalled();
      expect(screen.queryByText(customer.email)).not.toBeInTheDocument();
    },
  );
  it("redirige sin autenticación y no consulta datos", () => {
    session.isSignedIn = false;
    mount();
    expect(screen.getByText("Ingreso administrativo")).toBeInTheDocument();
    expect(api).not.toHaveBeenCalled();
  });
  it.each([401, 403])("oculta datos cacheados si GET responde %s", async (status) => {
    mount("/admin/pedidos/RM-000001");
    await screen.findByText(customer.email);
    api.mockRejectedValue(new ApiError(status, "permission_denied", "technical"));
    fireEvent.click(screen.getByRole("button", { name: "Actualizar pedido" }));
    await screen.findByRole("alert");
    expect(screen.queryByText(customer.email)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Pasar a/ })).not.toBeInTheDocument();
  });
  it("limpia la caché al cambiar sesión, cuenta o rol y aborta consultas pendientes", async () => {
    const view = mount();
    await screen.findByText(customer.email);
    const signal = api.mock.calls[0][1].signal as AbortSignal;
    Object.assign(session, { userId: "customer-2", sessionId: "session-2", role: "customer" });
    view.redraw();
    expect(screen.queryByText(customer.email)).not.toBeInTheDocument();
    expect(view.client.getQueriesData({ queryKey: ["admin-orders", "admin-1"] })).toHaveLength(0);
    expect(signal).toBeInstanceOf(AbortSignal);
  });
});

describe("cambios manuales", () => {
  it.each([
    ["payment_approved", "in_preparation"],
    ["in_preparation", "shipped"],
    ["shipped", "delivered"],
  ] as const)("confirma %s → %s con nota e historial del servidor", async (from, to) => {
    current = { ...base, status: from, status_label: orderStatusLabels[from] };
    mount("/admin/pedidos/RM-000001");
    const note = await screen.findByLabelText("Nota (opcional)");
    expect(note).toHaveAttribute("maxlength", "255");
    fireEvent.change(note, { target: { value: "  Preparación verificada  " } });
    const dialog = await openChange();
    expect(patchCalls()).toHaveLength(0);
    expect(dialog).toHaveTextContent(orderStatusLabels[to]);
    fireEvent.click(within(dialog).getByRole("button", { name: "Confirmar cambio" }));
    await screen.findByText(`Estado actualizado a ${orderStatusLabels[to]}.`);
    expect(api).toHaveBeenCalledWith("/admin/orders/RM-000001/status", {
      method: "PATCH",
      json: { status: to, note: "Preparación verificada" },
    });
    expect(
      screen.getByRole("heading", { name: `Estado actual: ${orderStatusLabels[to]}` }),
    ).toBeInTheDocument();
    const history = screen.getByRole("list", { name: "Historial del pedido" });
    expect(within(history).getByText("Origen: Administrador")).toBeInTheDocument();
    expect(within(history).getByText("Preparación verificada")).toBeInTheDocument();
  });
  it("cancelar el diálogo no envía cambios y devuelve el foco", async () => {
    mount("/admin/pedidos/RM-000001");
    const dialog = await openChange();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancelar" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    expect(patchCalls()).toHaveLength(0);
    expect(screen.getByRole("button", { name: "Pasar a En preparación" })).toHaveFocus();
  });
  it.each(["pending_payment", "payment_rejected", "cancelled", "delivered"] as const)(
    "no ofrece acciones para %s",
    async (status) => {
      current = { ...base, status, status_label: orderStatusLabels[status] };
      mount("/admin/pedidos/RM-000001");
      await screen.findByText("Este estado no permite cambios manuales.");
      expect(screen.queryByRole("button", { name: /^Pasar a/ })).not.toBeInTheDocument();
    },
  );
  it("no actualiza optimistamente y evita doble envío", async () => {
    mount("/admin/pedidos/RM-000001");
    await openChange();
    let resolve!: (value: AdminOrderDetail) => void;
    api.mockImplementationOnce(
      () =>
        new Promise<AdminOrderDetail>((done) => {
          resolve = done;
        }),
    );
    const button = screen.getByRole("button", { name: "Confirmar cambio" });
    fireEvent.click(button);
    fireEvent.click(button);
    await waitFor(() => expect(patchCalls()).toHaveLength(1));
    expect(screen.getByText("Estado actual: Pago aprobado")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Guardando…" })).toBeDisabled();
    await act(async () =>
      resolve({ ...base, status: "in_preparation", status_label: "En preparación" }),
    );
    await screen.findByText("Estado actualizado a En preparación.");
    expect(patchCalls()).toHaveLength(1);
  });
  it("refresca un estado obsoleto rechazado por invalid_status_transition", async () => {
    mount("/admin/pedidos/RM-000001");
    await openChange();
    current = { ...base, status: "delivered", status_label: "Entregado" };
    api.mockRejectedValueOnce(new ApiError(400, "invalid_status_transition", "technical"));
    fireEvent.click(screen.getByRole("button", { name: "Confirmar cambio" }));
    await screen.findByText(/El estado del pedido cambió/);
    await screen.findByRole("heading", { name: "Estado actual: Entregado" });
    expect(screen.queryByRole("button", { name: /^Pasar a/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/Estado actualizado a/)).not.toBeInTheDocument();
  });
  it.each([0, 400, 401, 403, 404])("maneja error PATCH %s sin éxito falso", async (status) => {
    mount("/admin/pedidos/RM-000001");
    await openChange();
    api.mockRejectedValueOnce(new ApiError(status, "unknown", "technical"));
    if ([401, 403, 404].includes(status))
      api.mockRejectedValue(new ApiError(status, "unknown", "technical"));
    fireEvent.click(screen.getByRole("button", { name: "Confirmar cambio" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    expect(screen.getAllByRole("alert").length).toBeGreaterThan(0);
    expect(screen.queryByText(/Estado actualizado a/)).not.toBeInTheDocument();
    expect(screen.queryByText("technical")).not.toBeInTheDocument();
    if ([401, 403, 404].includes(status))
      expect(screen.queryByText(customer.email)).not.toBeInTheDocument();
  });
  it("invalida el listado cacheado y muestra el cambio al regresar", async () => {
    const view = mount();
    await screen.findByText("Luis Gómez");
    fireEvent.click(screen.getByRole("link", { name: "Ver detalle de RM-000001" }));
    await openChange();
    fireEvent.click(screen.getByRole("button", { name: "Confirmar cambio" }));
    await screen.findByText("Estado actualizado a En preparación.");
    expect(
      view.client.getQueryState(["admin-orders", "admin-1", "session-1", "list", 1, ""])
        ?.isInvalidated,
    ).toBe(true);
    fireEvent.click(screen.getByRole("link", { name: "Volver a pedidos" }));
    await screen.findByText("En preparación", { selector: "span" });
  });
  it("una respuesta PATCH tardía no restaura datos de una sesión cerrada", async () => {
    const view = mount("/admin/pedidos/RM-000001");
    await openChange();
    let resolve!: (value: AdminOrderDetail) => void;
    api.mockImplementationOnce(
      () =>
        new Promise<AdminOrderDetail>((done) => {
          resolve = done;
        }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Confirmar cambio" }));
    await waitFor(() => expect(patchCalls()).toHaveLength(1));
    Object.assign(session, { userId: null, isSignedIn: false });
    view.redraw();
    await act(async () =>
      resolve({ ...base, status: "in_preparation", status_label: "En preparación" }),
    );
    expect(screen.getByText("Ingreso administrativo")).toBeInTheDocument();
    expect(screen.queryByText(customer.email)).not.toBeInTheDocument();
    expect(view.client.getQueriesData({ queryKey: ["admin-orders", "admin-1"] })).toHaveLength(0);
  });
});

describe("observar eventos reales", () => {
  it("ordena cambios simultáneos por id sin unir transiciones", async () => {
    current = {
      ...base,
      status: "cancelled",
      status_label: "Cancelado",
      status_history: [
        {
          ...base.status_history[0],
          id: 4,
          from_status: "payment_rejected",
          from_status_label: "Pago rechazado",
          to_status: "cancelled",
          to_status_label: "Cancelado",
          note: "Cancelación por rechazo",
        },
        {
          ...base.status_history[0],
          id: 3,
          to_status: "payment_rejected",
          to_status_label: "Pago rechazado",
          note: "Rechazo recibido",
        },
      ],
    };
    mount("/admin/pedidos/RM-000001");
    const history = await screen.findByRole("list", { name: "Historial del pedido" });
    const entries = within(history).getAllByRole("listitem");
    expect(entries).toHaveLength(2);
    expect(entries[0]).toHaveTextContent("Rechazo recibido");
    expect(entries[1]).toHaveTextContent("Cancelación por rechazo");
  });
  it.each(["list", "detail"])(
    "actualiza %s con GET cada 15 segundos, pausa al perder foco y permite refresco manual",
    async (kind) => {
      vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
      mount(kind === "list" ? "/admin/pedidos" : "/admin/pedidos/RM-000001");
      await screen.findByText(kind === "list" ? "Luis Gómez" : customer.email);
      current = { ...base, status: "shipped", status_label: "Enviado" };
      rows = [current];
      const count = api.mock.calls.length;
      act(() => focusManager.setFocused(false));
      await act(async () => {
        vi.advanceTimersByTime(30_000);
      });
      expect(api).toHaveBeenCalledTimes(count);
      act(() => focusManager.setFocused(true));
      await screen.findByText(kind === "list" ? "Enviado" : "Estado actual: Enviado");
      const afterFocus = api.mock.calls.length;
      await act(async () => {
        vi.advanceTimersByTime(15_000);
      });
      await waitFor(() => expect(api.mock.calls.length).toBeGreaterThan(afterFocus));
      fireEvent.click(
        screen.getByRole("button", {
          name: kind === "list" ? "Actualizar pedidos" : "Actualizar pedido",
        }),
      );
      await waitFor(() => expect(api.mock.calls.length).toBeGreaterThan(afterFocus + 1));
      expect(
        api.mock.calls.every(
          ([path, options]) => !path.includes("payments/sync") && !options?.method,
        ),
      ).toBe(true);
    },
  );
  it("deja de consultar el detalle de un pedido cancelado", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
    current = { ...base, status: "cancelled", status_label: "Cancelado" };
    mount("/admin/pedidos/RM-000001");
    await screen.findByText("Estado actual: Cancelado");
    const count = api.mock.calls.length;
    await act(async () => {
      vi.advanceTimersByTime(60_000);
    });
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
    expect(api).toHaveBeenCalledTimes(count);
  });
  it("los refrescos duplicados o contradictorios conservan el estado e historial del backend", async () => {
    mount("/admin/pedidos/RM-000001");
    await screen.findByText(customer.email);
    for (let i = 0; i < 3; i++) {
      fireEvent.click(screen.getByRole("button", { name: "Actualizar pedido" }));
      await waitFor(() =>
        expect(screen.getByRole("button", { name: "Actualizar pedido" })).toBeEnabled(),
      );
    }
    expect(
      within(screen.getByRole("list", { name: "Historial del pedido" })).getAllByRole("listitem"),
    ).toHaveLength(2);
    expect(
      screen.getByRole("heading", { name: "Estado actual: Pago aprobado" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/needs_review/)).not.toBeInTheDocument();
  });
});
