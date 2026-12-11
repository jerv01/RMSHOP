import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { StoreLayout } from "@/app/layouts/StoreLayout";
import { LegalAdminPage } from "@/features/admin/legal/LegalAdminPage";
import { CheckoutPage } from "@/features/checkout/CheckoutPage";
import { DataPolicyPage } from "./DataPolicyPage";
import { TermsPage, WarrantyPage } from "./LegalDocumentPage";

const authState = vi.hoisted(() => ({
  isLoaded: true,
  isSignedIn: false,
  userId: null as string | null,
  getToken: vi.fn(async () => null as string | null),
}));

vi.mock("@clerk/react", () => ({
  useAuth: () => authState,
  useClerk: () => ({ signOut: vi.fn() }),
}));

vi.mock("@mercadopago/sdk-react", () => ({
  initMercadoPago: vi.fn(),
  CardPayment: () => <div data-testid="mp-card-brick" />,
}));

vi.mock("@/shared/lib/env", () => ({
  env: {
    apiUrl: "http://localhost:8000",
    clerkPublishableKey: "pk_test_123",
    mercadopagoPublicKey: "",
  },
}));

const fetchMock = vi.fn();

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderWithRouter(ui: ReactNode, initialEntries: string[] = ["/"]) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const CONTACT = {
  whatsapp_number: "573115550199",
  display_number: "+57 311 555 0199",
  whatsapp_url: "https://wa.me/573115550199?text=Hola%20RM%20Shop",
  whatsapp_message: "Hola RM Shop",
  updated_at: "2026-12-10T15:00:00-05:00",
};

const DOCUMENTS = {
  "datos-personales": {
    slug: "datos-personales",
    title: "Política de Tratamiento de Datos Personales",
    content: "Tratamos tus datos bajo la Ley 1581 de 2012.\n\nNo almacenamos tarjetas.",
    updated_at: "2026-12-10T15:00:00-05:00",
    post_sale_contact: null,
  },
  terminos: {
    slug: "terminos",
    title: "Términos y Condiciones",
    content: "Envíos exclusivos en Cali, Palmira, Jamundí y Yumbo.\n\nReserva de 15 minutos.",
    updated_at: "2026-12-10T15:00:00-05:00",
    post_sale_contact: CONTACT,
  },
  garantias: {
    slug: "garantias",
    title: "Política de Garantías",
    content: "Cambios y garantías sujetos a revisión de prenda.",
    updated_at: "2026-12-10T15:00:00-05:00",
    post_sale_contact: CONTACT,
  },
};

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  authState.isLoaded = true;
  authState.isSignedIn = false;
  authState.userId = null;
  authState.getToken.mockResolvedValue(null);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("HU-55, HU-56, HU-57 y HU-58: páginas legales y postventa", () => {
  it("muestra Política de Tratamiento de Datos sin WhatsApp (HU-55, AC-HU-58-3)", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(DOCUMENTS["datos-personales"]));

    renderWithRouter(
      <Routes>
        <Route path="/datos-personales" element={<DataPolicyPage />} />
      </Routes>,
      ["/datos-personales"],
    );

    expect(await screen.findByText(/Última actualización:/)).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Política de Tratamiento de Datos Personales" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Tratamos tus datos bajo la Ley 1581/)).toBeInTheDocument();
    expect(screen.queryByText(/WhatsApp/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /WhatsApp/i })).not.toBeInTheDocument();
  });

  it.each([
    { path: "/terminos", slug: "terminos" as const, heading: "Términos y Condiciones" },
    { path: "/garantias", slug: "garantias" as const, heading: "Política de Garantías" },
  ])(
    "muestra $heading con enlace 1 clic a WhatsApp y número visible de respaldo (HU-56, HU-57, HU-58)",
    async ({ path, slug, heading }) => {
      fetchMock.mockResolvedValueOnce(jsonResponse(DOCUMENTS[slug]));

      renderWithRouter(
        <Routes>
          <Route path="/terminos" element={<TermsPage />} />
          <Route path="/garantias" element={<WarrantyPage />} />
        </Routes>,
        [path],
      );

      expect(await screen.findByText(/Última actualización:/)).toBeInTheDocument();
      expect(screen.getByRole("heading", { name: heading })).toBeInTheDocument();

      const whatsappLink = screen.getByRole("link", { name: /Contactar por WhatsApp/i });
      expect(whatsappLink).toHaveAttribute("href", CONTACT.whatsapp_url);
      expect(screen.getByRole("link", { name: "+57 311 555 0199" })).toHaveAttribute(
        "href",
        "tel:+573115550199",
      );
    },
  );

  it("muestra error con botón Reintentar y recupera la página al reintentar", async () => {
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse({ code: "internal_error", message: "Falla temporal." }, 500),
      )
      .mockResolvedValueOnce(jsonResponse(DOCUMENTS.terminos));

    renderWithRouter(
      <Routes>
        <Route path="/terminos" element={<TermsPage />} />
      </Routes>,
      ["/terminos"],
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No se pudo completar la operación. Intenta de nuevo.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Reintentar" }));

    expect(await screen.findByText(/Última actualización:/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Términos y Condiciones" })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("muestra los 3 enlaces legales en el footer global sin contacto de WhatsApp (AC-HU-58-3)", () => {
    renderWithRouter(
      <Routes>
        <Route element={<StoreLayout />}>
          <Route path="/" element={<p>Catálogo público</p>} />
        </Route>
      </Routes>,
      ["/"],
    );

    const footer = screen.getByRole("contentinfo");
    const legalNav = within(footer).getByRole("navigation", { name: "Información legal" });

    expect(within(legalNav).getByRole("link", { name: "Tratamiento de datos" })).toHaveAttribute(
      "href",
      "/datos-personales",
    );
    expect(within(legalNav).getByRole("link", { name: "Términos y condiciones" })).toHaveAttribute(
      "href",
      "/terminos",
    );
    expect(within(legalNav).getByRole("link", { name: "Política de garantías" })).toHaveAttribute(
      "href",
      "/garantias",
    );
    expect(within(footer).queryByText(/WhatsApp/i)).not.toBeInTheDocument();
  });

  it("muestra acceso a Términos y Condiciones desde el checkout sin bloquear la compra (AC-HU-56-3)", async () => {
    authState.isSignedIn = true;
    authState.userId = "customer-1";
    authState.getToken.mockResolvedValue("customer-token");

    fetchMock.mockResolvedValueOnce(
      jsonResponse({
        id: 1,
        total_items: 1,
        total_price: "75000",
        items: [
          {
            id: 10,
            variant_id: 101,
            product_id: 1,
            product_name: "Camiseta RM",
            product_slug: "camiseta-rm",
            color: "Negro",
            size: "M",
            quantity: 1,
            unit_price: "75000",
            subtotal: "75000",
            reservation_expires_at: "2026-12-10T20:00:00Z",
            is_reservation_active: true,
            time_remaining_seconds: 900,
            reservation_status: "active",
            reservation_message: null,
          },
        ],
      }),
    );

    renderWithRouter(<CheckoutPage />);

    const summary = await screen.findByLabelText("Resumen de la compra");
    const termsLink = within(summary).getByRole("link", { name: "Términos y condiciones" });
    expect(termsLink).toHaveAttribute("href", "/terminos");
    expect(within(summary).getByRole("link", { name: "Política de garantías" })).toHaveAttribute(
      "href",
      "/garantias",
    );
    expect(within(summary).queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("permite al administrador editar un documento legal y el contacto de WhatsApp", async () => {
    authState.isSignedIn = true;
    authState.userId = "admin-1";
    authState.getToken.mockResolvedValue("admin-token");

    fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/admin/legal") && (!init?.method || init.method === "GET")) {
        return jsonResponse({
          documents: [
            {
              slug: "datos-personales",
              title: DOCUMENTS["datos-personales"].title,
              content: DOCUMENTS["datos-personales"].content,
              updated_at: DOCUMENTS["datos-personales"].updated_at,
            },
            {
              slug: "terminos",
              title: DOCUMENTS.terminos.title,
              content: DOCUMENTS.terminos.content,
              updated_at: DOCUMENTS.terminos.updated_at,
            },
            {
              slug: "garantias",
              title: DOCUMENTS.garantias.title,
              content: DOCUMENTS.garantias.content,
              updated_at: DOCUMENTS.garantias.updated_at,
            },
          ],
          post_sale_contact: CONTACT,
        });
      }
      if (url.endsWith("/api/v1/admin/legal/documents/garantias") && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body)) as { title: string; content: string };
        return jsonResponse({
          slug: "garantias",
          title: body.title,
          content: body.content,
          updated_at: "2026-12-10T16:30:00-05:00",
        });
      }
      if (url.endsWith("/api/v1/admin/legal/contact") && init?.method === "PATCH") {
        return jsonResponse({
          whatsapp_number: "573205551234",
          display_number: "+57 320 555 1234",
          whatsapp_url: "https://wa.me/573205551234?text=Soporte%20RM",
          whatsapp_message: "Soporte RM",
          updated_at: "2026-12-10T16:35:00-05:00",
        });
      }
      return jsonResponse({ code: "not_found", message: "No encontrado" }, 404);
    });

    renderWithRouter(<LegalAdminPage />);

    const warrantyTab = await screen.findByRole("button", { name: "Política de garantías" });
    fireEvent.click(warrantyTab);
    fireEvent.change(screen.getByLabelText("Título del documento"), {
      target: { value: "Política de Garantías Actualizada" },
    });
    fireEvent.change(
      screen.getByLabelText("Contenido (separa los párrafos con una línea en blanco)"),
      {
        target: { value: "Garantía vigente de 30 días." },
      },
    );
    fireEvent.click(screen.getByRole("button", { name: "Guardar documento" }));

    expect(await screen.findByText(/Documento actualizado correctamente/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Número de WhatsApp (con indicativo)"), {
      target: { value: "+57 320 555 1234" },
    });
    fireEvent.change(screen.getByLabelText("Mensaje prellenado (opcional)"), {
      target: { value: "Soporte RM" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Guardar contacto" }));

    await waitFor(() => {
      expect(
        screen.getByText(/Contacto de postventa guardado \(\+57 320 555 1234\)/),
      ).toBeInTheDocument();
    });
  });

  it("HU-63: vincula los errores simultáneos de título y contenido sin guardar", async () => {
    authState.isSignedIn = true;
    authState.userId = "admin-1";
    fetchMock.mockResolvedValue(
      jsonResponse({ documents: [DOCUMENTS.terminos], post_sale_contact: CONTACT }),
    );
    renderWithRouter(<LegalAdminPage />);
    const title = await screen.findByRole("textbox", { name: "Título del documento" });
    const content = screen.getByRole("textbox", { name: /Contenido/ });
    fireEvent.change(title, { target: { value: "   " } });
    fireEvent.change(content, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Guardar documento" }));
    for (const control of [title, content]) {
      expect(control).toHaveAttribute("aria-invalid", "true");
      expect(document.getElementById(control.getAttribute("aria-describedby")!)).toHaveAttribute(
        "role",
        "alert",
      );
    }
    expect(fetchMock.mock.calls.some(([, options]) => options?.method === "PATCH")).toBe(false);
  });
});
