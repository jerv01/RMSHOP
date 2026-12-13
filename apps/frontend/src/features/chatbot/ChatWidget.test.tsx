import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ChatWidget } from "./ChatWidget";
import type { ChatReply, ChatUsage } from "./types";

const session = vi.hoisted(() => ({
  isLoaded: true,
  isSignedIn: true as boolean,
  userId: "customer-a" as string | null,
  getToken: vi.fn(async () => "customer-token"),
}));
const clerk = vi.hoisted(() => ({ openSignIn: vi.fn(), signOut: vi.fn() }));

vi.mock("@clerk/react", () => ({
  useAuth: () => session,
  useClerk: () => clerk,
}));

const usage = (remaining: number, limit = 20): ChatUsage => ({
  used: limit - remaining,
  limit,
  remaining,
  resets_at: "2026-12-05T00:00:00-05:00",
});

const buzoReply: ChatReply = {
  reply: "Sí, el Buzo Oversize RM negro talla M está disponible (3 unidades).",
  status: "ok",
  products: [
    {
      slug: "buzo-oversize-rm",
      name: "Buzo Oversize RM",
      price: "150000",
      image_url: null,
      image_alt: "Buzo Oversize RM",
      variants: [
        { id: 11, color: "Negro", size: "M", available_stock: 3 },
        { id: 12, color: "Negro", size: "L", available_stock: 0 },
      ],
    },
  ],
  actions: [],
  cart_updated: false,
  checkout_ready: false,
  suggest_catalog: false,
  usage: usage(19),
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const fetchMock = vi.fn();
let usageResponse: () => Response;
let chatResponse: (body: { message: string }) => Response;

function callsTo(path: string, method = "GET") {
  return fetchMock.mock.calls.filter(
    ([url, init]) =>
      new URL(url).pathname === `/api/v1${path}` && (init?.method ?? "GET") === method,
  );
}

function renderWidget(
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
) {
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ChatWidget />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function openChat() {
  await userEvent.click(screen.getByRole("button", { name: "Abrir asistente de RM Shop" }));
  return screen.getByRole("dialog", { name: "Asistente RM Shop" });
}

async function ask(text: string) {
  await userEvent.type(screen.getByLabelText("Escribe tu pregunta"), `${text}{Enter}`);
}

beforeEach(() => {
  Object.assign(session, { isLoaded: true, isSignedIn: true, userId: "customer-a" });
  clerk.openSignIn.mockClear();
  usageResponse = () => json(usage(20));
  chatResponse = () => json(buzoReply);
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
    const path = new URL(url).pathname;
    if (path === "/api/v1/chat/usage") return usageResponse();
    if (path === "/api/v1/chat/messages" && init?.method === "POST") {
      return chatResponse(JSON.parse(init.body as string));
    }
    if (path === "/api/v1/cart/items" && init?.method === "POST") {
      return json({ id: 1, total_items: 1, total_price: "150000", items: [] });
    }
    throw new Error(`Solicitud inesperada: ${init?.method ?? "GET"} ${path}`);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => vi.unstubAllGlobals());

describe("HU-50: chatbot solo con sesión", () => {
  it("invita al visitante a iniciar sesión sin abrir la conversación ni llamar a la API", async () => {
    Object.assign(session, { isSignedIn: false, userId: null });
    renderWidget();

    const dialog = await openChat();

    expect(within(dialog).getByText(/Inicia sesión para conversar/)).toBeInTheDocument();
    expect(within(dialog).queryByLabelText("Escribe tu pregunta")).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Iniciar sesión" }));
    expect(clerk.openSignIn).toHaveBeenCalledTimes(1);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("no consulta la API mientras el chat está cerrado", () => {
    renderWidget();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("el cliente escribe y ve la respuesta con datos reales y la opción de agregar", async () => {
    renderWidget();
    await openChat();
    expect(await screen.findByText("Te quedan 20 mensajes hoy")).toBeInTheDocument();

    await ask("¿Hay buzo negro talla M?");

    expect(await screen.findByText(buzoReply.reply)).toBeInTheDocument();
    const posts = callsTo("/chat/messages", "POST");
    expect(posts).toHaveLength(1);
    expect(JSON.parse(posts[0][1].body)).toEqual({
      message: "¿Hay buzo negro talla M?",
      history: [],
    });
    expect(new Headers(posts[0][1].headers).get("Authorization")).toBe("Bearer customer-token");

    const card = screen.getByRole("article", { name: "Buzo Oversize RM" });
    expect(within(card).getByText("Disponible (3)")).toBeInTheDocument();
    expect(within(card).getByText("Agotada")).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Ver producto" })).toHaveAttribute(
      "href",
      "/producto/buzo-oversize-rm",
    );
    expect(screen.getByText("Te quedan 19 mensajes hoy")).toBeInTheDocument();

    await userEvent.click(
      within(card).getByRole("button", { name: "Agregar Buzo Oversize RM Negro · M al carrito" }),
    );
    expect(await within(card).findByText("Agregado")).toBeInTheDocument();
    expect(JSON.parse(callsTo("/cart/items", "POST")[0][1].body)).toEqual({
      variant_id: 11,
      quantity: 1,
    });
    // La variante agotada no ofrece agregar.
    expect(within(card).getAllByRole("button")).toHaveLength(1);
  });

  it("envía el historial reciente de la conversación en el siguiente mensaje", async () => {
    renderWidget();
    await openChat();
    await ask("¿Hay buzo negro talla M?");
    await screen.findByText(buzoReply.reply);

    chatResponse = () => json({ ...buzoReply, reply: "En L está agotado.", products: [] });
    await ask("¿Y en L?");
    await screen.findByText("En L está agotado.");

    const second = JSON.parse(callsTo("/chat/messages", "POST")[1][1].body);
    expect(second).toEqual({
      message: "¿Y en L?",
      history: [
        { role: "user", text: "¿Hay buzo negro talla M?" },
        { role: "model", text: buzoReply.reply },
      ],
    });
  });

  it("si la sesión vence, pide iniciar sesión y conserva el mensaje sin enviar", async () => {
    chatResponse = () =>
      json(
        {
          code: "authentication_failed",
          message: "Tu sesión no es válida o venció.",
          fields: {},
        },
        401,
      );
    renderWidget();
    await openChat();

    await ask("¿Hay buzo negro talla M?");

    expect(await screen.findByText(/Tu sesión venció/)).toHaveTextContent("tu carrito se conserva");
    expect(screen.getByLabelText("Escribe tu pregunta")).toHaveValue("¿Hay buzo negro talla M?");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar sesión" }));
    expect(clerk.openSignIn).toHaveBeenCalledTimes(1);
  });

  it("una respuesta fuera de tema o fallida sugiere navegar el catálogo", async () => {
    chatResponse = () =>
      json({
        ...buzoReply,
        reply: "Solo puedo ayudarte con productos de RM Shop. Te invito a navegar el catálogo.",
        status: "out_of_scope",
        products: [],
      });
    renderWidget();
    await openChat();

    await ask("¿Quién ganó el mundial?");

    expect(await screen.findByText(/Solo puedo ayudarte/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver catálogo" })).toHaveAttribute("href", "/");
  });

  it("terminar la conversación la borra e informa que no se guarda", async () => {
    renderWidget();
    await openChat();
    expect(screen.getByText(/Esta conversación no se guarda/)).toBeInTheDocument();
    await ask("¿Hay buzo negro talla M?");
    await screen.findByText(buzoReply.reply);

    await userEvent.click(screen.getByRole("button", { name: "Terminar conversación" }));

    expect(screen.queryByText(buzoReply.reply)).not.toBeInTheDocument();
    expect(screen.getByText(/Conversación borrada; no guardamos tus mensajes/)).toBeInTheDocument();
  });

  it("Esc cierra la ventana del chat", async () => {
    renderWidget();
    await openChat();

    await userEvent.keyboard("{Escape}");

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Abrir asistente de RM Shop" })).toHaveFocus();
  });
});

describe("HU-51: límite de uso por cliente", () => {
  it("el último mensaje permitido se responde y luego se deshabilita el envío", async () => {
    usageResponse = () => json(usage(1));
    chatResponse = () => json({ ...buzoReply, usage: usage(0) });
    renderWidget();
    await openChat();
    expect(await screen.findByText("Te queda 1 mensaje hoy")).toBeInTheDocument();

    await ask("¿Hay buzo negro talla M?");

    expect(await screen.findByText(buzoReply.reply)).toBeInTheDocument();
    expect(screen.getByText(/Has alcanzado tu límite de uso/)).toBeInTheDocument();
    expect(screen.getByLabelText("Escribe tu pregunta")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Enviar mensaje" })).toBeDisabled();
  });

  it("si el servidor rechaza por límite, muestra el aviso y bloquea el envío", async () => {
    chatResponse = () =>
      json(
        { code: "chat_limit_reached", message: "Has alcanzado tu límite de uso.", fields: {} },
        429,
      );
    renderWidget();
    await openChat();

    await ask("Hola");

    expect(await screen.findByText(/Has alcanzado tu límite de uso/)).toBeInTheDocument();
    expect(screen.getByLabelText("Escribe tu pregunta")).toBeDisabled();
    expect(screen.queryByText("Hola", { selector: "div" })).not.toBeInTheDocument();
  });

  it("con el límite agotado al abrir, no se puede escribir", async () => {
    usageResponse = () => json(usage(0));
    renderWidget();
    await openChat();

    await waitFor(() => expect(screen.getByLabelText("Escribe tu pregunta")).toBeDisabled());
    expect(callsTo("/chat/messages", "POST")).toHaveLength(0);
  });
});

describe("HU-52b: recomendaciones", () => {
  it("sin opciones con stock, sugiere navegar el catálogo", async () => {
    chatResponse = () =>
      json({
        ...buzoReply,
        reply: "No tengo prendas disponibles con esas características.",
        products: [],
        suggest_catalog: true,
      });
    renderWidget();
    await openChat();

    await ask("Busco algo para el frío en talla XS");

    expect(await screen.findByText(/No tengo prendas disponibles/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver catálogo" })).toHaveAttribute("href", "/");
  });
});

describe("HU-53 y HU-53b: carrito desde la conversación", () => {
  it("confirma con datos reales y refresca el carrito cuando el asistente lo cambia", async () => {
    chatResponse = () =>
      json({
        ...buzoReply,
        reply: "Listo, agregué el buzo negro M a tu carrito.",
        products: [],
        actions: [
          {
            type: "add",
            product_name: "Buzo Oversize RM",
            color: "Negro",
            size: "M",
            quantity: 1,
          },
        ],
        cart_updated: true,
      });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidate = vi.spyOn(client, "invalidateQueries");
    renderWidget(client);
    await openChat();

    await ask("Agrega el buzo negro M");

    const confirmations = await screen.findByRole("list", { name: "Cambios en tu carrito" });
    expect(confirmations).toHaveTextContent("Agregado al carrito: Buzo Oversize RM · Negro · M (1)");
    expect(screen.getByRole("link", { name: "Ver carrito" })).toHaveAttribute("href", "/carrito");
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["cart", "customer-a"] });
  });

  it("sin cambios en el carrito no lo vuelve a consultar", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidate = vi.spyOn(client, "invalidateQueries");
    renderWidget(client);
    await openChat();

    await ask("¿Hay buzo negro talla M?");
    await screen.findByText(buzoReply.reply);

    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ["cart", "customer-a"] });
    expect(screen.queryByRole("list", { name: "Cambios en tu carrito" })).not.toBeInTheDocument();
  });
});

describe("HU-54: carrito listo para el pago", () => {
  it("muestra el botón «Ir al pago» que abre el checkout", async () => {
    chatResponse = () =>
      json({
        ...buzoReply,
        reply: "Tu carrito está listo. Usa el botón para pagar en la pasarela.",
        products: [],
        checkout_ready: true,
      });
    renderWidget();
    await openChat();

    await ask("Quiero pagar");

    expect(await screen.findByRole("link", { name: "Ir al pago" })).toHaveAttribute(
      "href",
      "/checkout",
    );
  });

  it("no envía datos de tarjeta, los oculta y recomienda no compartirlos", async () => {
    renderWidget();
    await openChat();

    await ask("Págame con 4111 1111 1111 1111");

    expect(await screen.findByText(/no compartas datos de tarjeta/)).toBeInTheDocument();
    expect(screen.getByText(/Págame con •••• 1111/)).toBeInTheDocument();
    expect(screen.queryByText(/4111 1111 1111 1111/)).not.toBeInTheDocument();
    expect(callsTo("/chat/messages", "POST")).toHaveLength(0);

    await ask("¿Hay buzo negro talla M?");
    await screen.findByText(buzoReply.reply);
    const body = callsTo("/chat/messages", "POST")[0][1].body as string;
    expect(body).not.toContain("4111");
  });
});
