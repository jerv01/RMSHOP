import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { RequireAuth } from "@/features/auth/RequireAuth";
import { formatCOP } from "@/shared/lib/formatCOP";
import { OrderResultPage } from "./OrderResultPage";
import { OrdersListPage } from "./OrdersListPage";
import { getCancellationReason, orderKeys } from "./api";
import type { OrderDetail, OrderStatusCode, OrderStatusHistoryEntry, OrderSummary } from "./types";

const session = vi.hoisted(() => ({
  isLoaded: true,
  isSignedIn: true,
  userId: "a" as string | null,
  getToken: vi.fn(async () => "token-a"),
}));
vi.mock("@clerk/react", () => ({ useAuth: () => session }));
vi.mock("@/shared/lib/env", () => ({ env: { apiUrl: "http://localhost:8000" } }));
vi.mock("@/features/checkout/PaymentMethodForm", () => ({
  PaymentMethodForm: () => <p>Formulario de pago</p>,
}));

const states: [OrderStatusCode, string][] = [
  ["pending_payment", "Pendiente de Pago"],
  ["payment_approved", "Pago aprobado"],
  ["payment_rejected", "Pago rechazado"],
  ["in_preparation", "En preparación"],
  ["shipped", "Enviado"],
  ["delivered", "Entregado"],
  ["cancelled", "Cancelado"],
];
const entry = (
  id: number,
  status: OrderStatusCode,
  automatic = false,
): OrderStatusHistoryEntry => ({
  id,
  from_status: id === 1 ? "" : "pending_payment",
  from_status_label: id === 1 ? "" : "Pendiente de Pago",
  to_status: status,
  to_status_label: states.find(([code]) => code === status)![1],
  is_automatic: automatic,
  note: status === "cancelled" && !automatic ? "Cancelado por el cliente antes del pago." : "",
  created_at: "2026-12-02T14:00:00Z",
});
function buildOrder(overrides: Partial<OrderDetail> = {}): OrderDetail {
  return {
    order_number: "RM-1",
    status: "pending_payment",
    status_label: "Pendiente de Pago",
    can_cancel: true,
    subtotal: "100000",
    shipping_cost: "5000",
    total: "105000",
    municipality: "Cali",
    address_line: "Calle 1",
    recipient_name: "Ana",
    phone: "3001234567",
    created_at: "2026-12-02T14:00:00Z",
    payment_expires_at: "2026-12-02T14:30:00Z",
    updated_at: "2026-12-02T14:00:00Z",
    status_history: [entry(1, "pending_payment")],
    items: [
      {
        id: 1,
        variant_id: 1,
        product_name: "Camiseta",
        color: "Negro",
        size: "M",
        unit_price: "50000",
        quantity: 2,
        subtotal: "100000",
      },
    ],
    ...overrides,
  };
}
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
let order: OrderDetail;
let orders: OrderSummary[];
let history: OrderStatusHistoryEntry[];
let detailResponse: () => Response | Promise<Response>;
let listResponse: () => Response | Promise<Response>;
let cancelResponse: () => Response | Promise<Response>;
const fetchMock = vi.fn();
function calls(path: string, method = "GET") {
  return fetchMock.mock.calls.filter(
    ([url, init]) =>
      new URL(url).pathname === `/api/v1${path}` && (init?.method ?? "GET") === method,
  );
}
function mount(
  path = "/pedidos/RM-1",
  client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  }),
) {
  function App() {
    return (
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route element={<RequireAuth />}>
              <Route path="/pedidos" element={<OrdersListPage />} />
              <Route path="/pedidos/:numero" element={<OrderResultPage />} />
            </Route>
            <Route path="/" element={<h1>Catálogo</h1>} />
            <Route path="/ingresar" element={<h1>Ingresar</h1>} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );
  }
  const view = render(<App />);
  return { ...view, client, changeAccount: () => view.rerender(<App />) };
}
async function openCancel() {
  await userEvent.click(await screen.findByRole("button", { name: "Cancelar pedido" }));
  return screen.getByRole("alertdialog", { name: "¿Cancelar este pedido?" });
}
beforeEach(() => {
  Object.assign(session, { isLoaded: true, isSignedIn: true, userId: "a" });
  session.getToken.mockResolvedValue("token-a");
  order = buildOrder();
  orders = [{ ...order, created_at: order.created_at! }];
  history = order.status_history;
  detailResponse = () => json(order);
  listResponse = () => json(orders);
  cancelResponse = () => {
    order = buildOrder({
      status: "cancelled",
      status_label: "Cancelado",
      can_cancel: false,
      status_history: [entry(1, "pending_payment"), entry(2, "cancelled")],
    });
    orders = [{ ...order, created_at: order.created_at! }];
    return json(order);
  };
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
    const path = new URL(url).pathname;
    if (path === "/api/v1/orders") return listResponse();
    if (path === "/api/v1/orders/RM-1" && (init?.method ?? "GET") === "GET")
      return detailResponse();
    if (path === "/api/v1/orders/RM-1/history") return json(history);
    if (path === "/api/v1/orders/RM-1/cancel" && init?.method === "POST") return cancelResponse();
    if (path === "/api/v1/orders/RM-1/payments/sync") return json({ order, payment: null });
    throw new Error(`Petición inesperada: ${path}`);
  });
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

describe("HU-29 listado y acceso", () => {
  it("muestra número, fecha local, COP, estado, enlace y respeta el orden completo del servidor", async () => {
    orders = Array.from({ length: 120 }, (_, i) => ({
      ...order,
      order_number: `RM-${120 - i}`,
      created_at: "2026-12-02T14:00:00Z",
    }));
    mount("/pedidos");
    const list = await screen.findByRole("list", { name: "Lista de mis pedidos" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(120);
    expect(new Set(rows.map((row) => within(row).getByRole("heading").textContent)).size).toBe(120);
    expect(within(rows[0]).getByRole("heading")).toHaveTextContent("RM-120");
    expect(within(rows[119]).getByRole("heading")).toHaveTextContent("RM-1");
    expect(rows[0]).toHaveTextContent(
      new Date(order.created_at!).toLocaleString("es-CO").replace(/\s/g, " "),
    );
    expect(rows[0]).toHaveTextContent(formatCOP(105000).replace(/\s/g, " "));
    expect(within(rows[0]).getByText("Pendiente de Pago")).toBeVisible();
    expect(within(rows[0]).getByRole("link")).toHaveAttribute("href", "/pedidos/RM-120");
    expect(calls("/orders")).toHaveLength(1);
    expect(new Headers(calls("/orders")[0][1].headers).get("Authorization")).toBe("Bearer token-a");
  });
  it("muestra el texto vacío exacto y permite volver al catálogo", async () => {
    orders = [];
    mount("/pedidos");
    expect(await screen.findByText("Aún no tienes pedidos", { exact: true })).toBeVisible();
    expect(screen.getByRole("link", { name: "Explorar catálogo" })).toHaveAttribute("href", "/");
  });
  it("muestra carga sin inventar pedidos", () => {
    listResponse = () => new Promise(() => {});
    mount("/pedidos");
    expect(screen.getByRole("status")).toHaveTextContent("Cargando…");
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
  });
  it("permite reintentar un fallo de red", async () => {
    listResponse = () => {
      throw new Error("Sin conexión");
    };
    mount("/pedidos");
    expect(await screen.findByRole("alert")).toHaveTextContent("Revisa tu conexión");
    listResponse = () => json(orders);
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("list")).toBeVisible();
  });
  it("no muestra pedidos de A al cambiar a B, tampoco durante su carga", async () => {
    const view = mount("/pedidos");
    await screen.findByText("RM-1");
    Object.assign(session, { userId: "b" });
    session.getToken.mockResolvedValue("token-b");
    listResponse = () => new Promise(() => {});
    view.changeAccount();
    expect(screen.queryByText("RM-1")).not.toBeInTheDocument();
    await waitFor(() => expect(calls("/orders")).toHaveLength(2));
    expect(new Headers(calls("/orders")[1][1].headers).get("Authorization")).toBe("Bearer token-b");
  });
  it("redirige sin sesión y no consulta la API", async () => {
    Object.assign(session, { isSignedIn: false, userId: null });
    mount("/pedidos");
    expect(await screen.findByRole("heading", { name: "Ingresar" })).toBeVisible();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("HU-30 estado real y HU-31 historial", () => {
  it.each(states)("presenta %s como texto en lista y detalle", async (status, label) => {
    order = buildOrder({ status, status_label: label, can_cancel: status === "pending_payment" });
    orders = [{ ...order, created_at: order.created_at! }];
    mount("/pedidos");
    expect(await screen.findByText(label)).toBeVisible();
    await userEvent.click(screen.getByRole("link", { name: "Ver detalle de RM-1" }));
    expect(await screen.findByText(`Estado: ${label}`)).toBeVisible();
    if (status !== "pending_payment")
      expect(screen.queryByRole("button", { name: "Cancelar pedido" })).not.toBeInTheDocument();
    expect(calls("/orders/RM-1/payments/sync", "POST")).toHaveLength(0);
  });
  it("actualiza En preparación a Enviado por GET y refresca la lista al volver", async () => {
    order = buildOrder({
      status: "in_preparation",
      status_label: "En preparación",
      can_cancel: false,
    });
    mount();
    await screen.findByText("Estado: En preparación");
    order = buildOrder({ status: "shipped", status_label: "Enviado", can_cancel: false });
    orders = [{ ...order, created_at: order.created_at! }];
    await userEvent.click(screen.getByRole("button", { name: "Actualizar estado" }));
    expect(await screen.findByText("Estado: Enviado")).toBeVisible();
    expect(screen.queryByText("Estado: En preparación")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "Mis pedidos" }));
    expect(await screen.findByText("Enviado")).toBeVisible();
  });
  it.each(["inexistente", "ajeno"])("muestra 404 para pedido %s sin exponer datos", async () => {
    detailResponse = () => json({ code: "not_found", message: "Not found" }, 404);
    mount();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No encontramos este pedido o no tienes acceso",
    );
    expect(screen.queryByText("Calle 1")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancelar pedido" })).not.toBeInTheDocument();
  });
  it("oculta el detalle anterior si un refresco revoca su acceso", async () => {
    mount();
    await screen.findByText("Estado: Pendiente de Pago");
    detailResponse = () => json({ code: "not_found", message: "No existe" }, 404);
    await userEvent.click(screen.getByRole("button", { name: "Actualizar estado" }));
    await screen.findByRole("alert");
    expect(screen.queryByRole("list", { name: "Artículos del pedido" })).not.toBeInTheDocument();
  });
  it("reintenta el detalle después de un fallo de red", async () => {
    detailResponse = () => {
      throw new Error("offline");
    };
    mount();
    await screen.findByRole("alert");
    detailResponse = () => json(order);
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("Estado: Pendiente de Pago")).toBeVisible();
  });
  it("no conserva el detalle de A al cambiar de cuenta", async () => {
    const view = mount();
    await screen.findByText("Estado: Pendiente de Pago");
    session.userId = "b";
    detailResponse = () => new Promise(() => {});
    view.changeAccount();
    expect(screen.queryByText("Estado: Pendiente de Pago")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancelar pedido" })).not.toBeInTheDocument();
  });
  it("precarga el estado inicial sin un GET redundante de historial", async () => {
    mount();
    const list = await screen.findByRole("list", { name: "Historial del pedido" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(1);
    expect(within(list).getByText("Pendiente de Pago")).toBeVisible();
    expect(calls("/orders/RM-1/history")).toHaveLength(0);
  });
  it("consulta el endpoint de historial y mantiene los cuatro registros simultáneos en orden, fechas, notas y origen", async () => {
    history = [
      entry(1, "pending_payment"),
      entry(2, "payment_approved", true),
      entry(3, "in_preparation"),
      entry(4, "shipped"),
    ];
    history[1].note = "MercadoPago: processed/accredited";
    history[3].note = "En camino";
    mount();
    await screen.findByText("Estado: Pendiente de Pago");
    await userEvent.click(screen.getByRole("button", { name: "Actualizar historial" }));
    const list = screen.getByRole("list", { name: "Historial del pedido" });
    await waitFor(() => expect(within(list).getAllByRole("listitem")).toHaveLength(4));
    const rows = within(list).getAllByRole("listitem");
    for (const [i, row] of rows.entries()) {
      expect(within(row).getByText(history[i].to_status_label)).toBeVisible();
      expect(row).toHaveTextContent(
        new Date(history[i].created_at).toLocaleString("es-CO").replace(/\s/g, " "),
      );
    }
    expect(rows[1]).toHaveTextContent("Cambio automático");
    expect(rows[2]).toHaveTextContent("Cambio manual");
    expect(rows[1]).toHaveTextContent("Confirmación recibida de la pasarela");
    expect(rows[3]).toHaveTextContent("En camino");
    expect(screen.queryByText(/processed\/accredited/)).not.toBeInTheDocument();
    expect(within(list).queryByRole("button")).not.toBeInTheDocument();
    expect(calls("/orders/RM-1/history")).toHaveLength(1);
  });
  it("el refresco del detalle también actualiza el historial sin otro GET", async () => {
    mount();
    await screen.findByText("Estado: Pendiente de Pago");
    order.status_history = [entry(1, "pending_payment"), entry(2, "payment_approved", true)];
    order.status = "payment_approved";
    order.status_label = "Pago aprobado";
    await userEvent.click(screen.getByRole("button", { name: "Actualizar estado" }));
    const list = screen.getByRole("list", { name: "Historial del pedido" });
    await waitFor(() => expect(within(list).getAllByRole("listitem")).toHaveLength(2));
    expect(calls("/orders/RM-1/history")).toHaveLength(0);
  });
  it("permite reintentar errores del endpoint dedicado de historial", async () => {
    const original = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (new URL(url).pathname.endsWith("/history"))
        return json({ code: "unknown_error", message: "Historial temporalmente inaccesible" }, 500);
      return original(url, init);
    });
    mount();
    await screen.findByText("Estado: Pendiente de Pago");
    await userEvent.click(screen.getByRole("button", { name: "Actualizar historial" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No se pudo completar la operación. Intenta de nuevo.",
    );
    fetchMock.mockImplementation(original);
    history = [entry(1, "pending_payment"), entry(2, "shipped")];
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    await waitFor(() =>
      expect(
        within(screen.getByRole("list", { name: "Historial del pedido" })).getAllByRole("listitem"),
      ).toHaveLength(2),
    );
  });
  it("conserva el seguimiento aunque falle la pasarela de pagos", async () => {
    const original = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (new URL(url).pathname.endsWith("/payments/sync"))
        return json(
          { code: "payment_gateway_unavailable", message: "Pasarela no disponible" },
          503,
        );
      return original(url, init);
    });
    mount();
    await screen.findByText("Estado: Pendiente de Pago");
    await userEvent.click(
      screen.getByRole("button", { name: "Consultar pago y opciones de pago" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No se pudo completar la operación. Intenta de nuevo.",
    );
    expect(screen.getByText("Estado: Pendiente de Pago")).toBeVisible();
    expect(screen.getByRole("list", { name: "Artículos del pedido" })).toBeVisible();
    expect(screen.queryByText("Formulario de pago")).not.toBeInTheDocument();
  });
  it("sincroniza pagos solamente cuando el cliente consulta sus opciones", async () => {
    mount();
    await screen.findByText("Estado: Pendiente de Pago");
    expect(calls("/orders/RM-1/payments/sync", "POST")).toHaveLength(0);
    await userEvent.click(
      screen.getByRole("button", { name: "Consultar pago y opciones de pago" }),
    );
    expect(await screen.findByText("Formulario de pago")).toBeVisible();
    expect(calls("/orders/RM-1/payments/sync", "POST")).toHaveLength(1);
  });
});

describe("HU-32 cancelación", () => {
  it("oculta el botón cuando can_cancel es falso aunque esté pendiente", async () => {
    order.can_cancel = false;
    mount();
    await screen.findByText("Estado: Pendiente de Pago");
    expect(screen.queryByRole("button", { name: "Cancelar pedido" })).not.toBeInTheDocument();
  });
  it("exige confirmar, permite volver y restaura el foco sin petición", async () => {
    mount();
    const dialog = await openCancel();
    expect(dialog).toHaveTextContent(
      "¿Seguro que deseas cancelar este pedido? Si confirmas, el pedido se cancelará y los productos volverán a estar disponibles",
    );
    expect(calls("/orders/RM-1/cancel", "POST")).toHaveLength(0);
    await userEvent.click(within(dialog).getByRole("button", { name: "Volver" }));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cancelar pedido" })).toHaveFocus();
    expect(calls("/orders/RM-1/cancel", "POST")).toHaveLength(0);
  });
  it("confirma el payload, actualiza detalle e historial, invalida lista, catálogo y carrito y conserva el pedido", async () => {
    const view = mount();
    await screen.findByText("Estado: Pendiente de Pago");
    view.client.setQueryData(["catalog", "products"], []);
    view.client.setQueryData(["cart", "a"], {});
    view.client.setQueryData(orderKeys.list("a"), orders);
    await openCancel();
    await userEvent.click(screen.getByRole("button", { name: "Confirmar cancelación" }));
    expect(await screen.findByText("Pedido cancelado correctamente.")).toBeVisible();
    expect(screen.getByText("Estado: Cancelado")).toBeVisible();
    expect(screen.getByText(/Cancelaste este pedido/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Cancelar pedido" })).not.toBeInTheDocument();
    expect(
      within(screen.getByRole("list", { name: "Historial del pedido" })).getByText("Cancelado"),
    ).toBeVisible();
    expect(JSON.parse(calls("/orders/RM-1/cancel", "POST")[0][1].body)).toEqual({
      confirmed: true,
    });
    expect(view.client.getQueryState(["catalog", "products"])?.isInvalidated).toBe(true);
    expect(view.client.getQueryState(["cart", "a"])?.isInvalidated).toBe(true);
    expect(view.client.getQueryState(orderKeys.list("a"))?.isInvalidated).toBe(true);
    await userEvent.click(screen.getByRole("link", { name: "Mis pedidos" }));
    expect(await screen.findByText("Cancelado")).toBeVisible();
    expect(screen.getByText("RM-1")).toBeVisible();
  });
  it("deshabilita confirmaciones repetidas y no muestra éxito antes del servidor", async () => {
    let finish!: (response: Response) => void;
    cancelResponse = () =>
      new Promise((resolve) => {
        finish = resolve;
      });
    mount();
    await openCancel();
    await userEvent.dblClick(screen.getByRole("button", { name: "Confirmar cancelación" }));
    expect(screen.getByRole("button", { name: "Cancelando…" })).toBeDisabled();
    expect(calls("/orders/RM-1/cancel", "POST")).toHaveLength(1);
    expect(screen.queryByText("Estado: Cancelado")).not.toBeInTheDocument();
    expect(screen.queryByText("Pedido cancelado correctamente.")).not.toBeInTheDocument();
    await act(async () =>
      finish(
        json(buildOrder({ status: "cancelled", status_label: "Cancelado", can_cancel: false })),
      ),
    );
    expect(await screen.findByText("Pedido cancelado correctamente.")).toBeVisible();
  });
  it("ante 409 prevalece el pago aprobado y se refrescan el estado, historial y lista", async () => {
    cancelResponse = () => {
      order = buildOrder({
        status: "payment_approved",
        status_label: "Pago aprobado",
        can_cancel: false,
        status_history: [entry(1, "pending_payment"), entry(2, "payment_approved", true)],
      });
      orders = [{ ...order, created_at: order.created_at! }];
      return json({ code: "order_not_cancellable", message: "No admite cancelación" }, 409);
    };
    mount();
    await openCancel();
    await userEvent.click(screen.getByRole("button", { name: "Confirmar cancelación" }));
    expect(await screen.findByText("Estado: Pago aprobado")).toBeVisible();
    expect(screen.getByRole("alert")).toHaveTextContent("ya no se puede cancelar");
    expect(screen.queryByText("Pedido cancelado correctamente.")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancelar pedido" })).not.toBeInTheDocument();
    expect(calls("/orders/RM-1").length).toBeGreaterThanOrEqual(2);
    await userEvent.click(screen.getByRole("link", { name: "Mis pedidos" }));
    expect(await screen.findByText("Pago aprobado")).toBeVisible();
  });
  it.each([400, 401, 404, 500, 0])(
    "maneja error %s sin mostrar cancelación ni éxito falsos",
    async (status) => {
      cancelResponse = () => {
        if (!status) throw new Error("offline");
        return json(
          {
            code: status === 400 ? "validation_error" : "not_found",
            message: "No se pudo cancelar",
          },
          status,
        );
      };
      mount();
      await openCancel();
      await userEvent.click(screen.getByRole("button", { name: "Confirmar cancelación" }));
      expect(await screen.findByRole("alert")).toBeVisible();
      expect(screen.queryByText("Pedido cancelado correctamente.")).not.toBeInTheDocument();
      expect(screen.queryByText("Estado: Cancelado")).not.toBeInTheDocument();
    },
  );
  it("no reutiliza pagos almacenados por otra cuenta", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(orderKeys.payment("a", "RM-1"), {
      order,
      payment: {
        method: "pse",
        status: "action_required",
        status_label: "Esperando acción",
        redirect_url: "https://banco.test/privado-a",
      },
    });
    session.userId = "b";
    mount("/pedidos/RM-1", client);
    await screen.findByText("Estado: Pendiente de Pago");
    expect(screen.queryByRole("link", { name: "Ir al portal del banco" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Consultar pago y opciones de pago" })).toBeVisible();
  });
  it("una cancelación tardía de A no actualiza el detalle ni muestra éxito en B", async () => {
    let finish!: (response: Response) => void;
    cancelResponse = () =>
      new Promise((resolve) => {
        finish = resolve;
      });
    const view = mount();
    await openCancel();
    await userEvent.click(screen.getByRole("button", { name: "Confirmar cancelación" }));
    session.userId = "b";
    view.changeAccount();
    await screen.findByText("Estado: Pendiente de Pago");
    const cancelled = buildOrder({
      status: "cancelled",
      status_label: "Cancelado",
      can_cancel: false,
    });
    await act(async () => finish(json(cancelled)));
    expect(screen.queryByText("Pedido cancelado correctamente.")).not.toBeInTheDocument();
    expect(screen.getByText("Estado: Pendiente de Pago")).toBeVisible();
    expect(view.client.getQueryData<OrderDetail>(orderKeys.detail("b", "RM-1"))?.status).toBe(
      "pending_payment",
    );
    expect(view.client.getQueryData<OrderDetail>(orderKeys.detail("a", "RM-1"))?.status).toBe(
      "cancelled",
    );
  });
  it("distingue cancelación voluntaria, rechazo, vencimiento y causa desconocida usando historial real", () => {
    const voluntary = buildOrder({
      status: "cancelled",
      status_history: [entry(1, "pending_payment"), entry(2, "cancelled")],
    });
    expect(getCancellationReason(voluntary, null)).toBe("voluntary");
    expect(
      getCancellationReason(
        buildOrder({
          status_history: [entry(1, "payment_rejected", true), entry(2, "cancelled", true)],
        }),
        null,
      ),
    ).toBe("rejected");
    expect(
      getCancellationReason(
        buildOrder({
          status_history: [
            { ...entry(2, "cancelled", true), note: "Sin respuesta del pago en 30 minutos" },
          ],
        }),
        null,
      ),
    ).toBe("timeout");
    expect(
      getCancellationReason(buildOrder({ status_history: [entry(2, "cancelled", true)] }), null),
    ).toBe("other");
  });
});
