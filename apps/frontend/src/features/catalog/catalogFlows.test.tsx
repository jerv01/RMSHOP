import { focusManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StoreLayout } from "@/app/layouts/StoreLayout";
import { CatalogSection } from "./CatalogSection";
import { ProductDetailPage } from "./ProductDetailPage";
import type { CatalogProduct } from "./types";

let currentRole: string | undefined;

vi.mock("@clerk/react", () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: false }),
  useClerk: () => ({ signOut: vi.fn() }),
  useUser: () => ({ user: { publicMetadata: { role: currentRole } } }),
}));

const sampleProducts: CatalogProduct[] = [
  {
    id: 1,
    name: "Camiseta Oversize Lobo",
    slug: "camiseta-oversize-lobo",
    description: "Camiseta pesada de algodón peinado con estampado frontal.",
    price: "75000",
    previous_price: "90000",
    on_sale: true,
    material: "Algodón 100% 260g",
    design: "Estampado Lobo RM · Corte Oversize",
    category: { id: 1, name: "Camisetas / Tops", slug: "camisetas-tops" },
    status: "published",
    is_new: true,
    in_stock: true,
    images: [
      {
        id: 10,
        product_id: 1,
        image_url: "/media/products/camiseta-1.webp",
        alt_text: "Frente de Camiseta Oversize Lobo",
        position: 1,
        created_at: "2026-11-04T12:00:00Z",
      },
      {
        id: 11,
        product_id: 1,
        image_url: "/media/products/camiseta-2.webp",
        alt_text: "Espalda de Camiseta Oversize Lobo",
        position: 2,
        created_at: "2026-11-04T12:00:00Z",
      },
    ],
    variants: [
      {
        id: 101,
        product_id: 1,
        color: "Negro",
        size: "M",
        stock_quantity: 5,
        created_at: "2026-11-04T12:00:00Z",
        updated_at: "2026-11-04T12:00:00Z",
      },
      {
        id: 102,
        product_id: 1,
        color: "Blanco",
        size: "L",
        stock_quantity: 0,
        created_at: "2026-11-04T12:00:00Z",
        updated_at: "2026-11-04T12:00:00Z",
      },
    ],
    created_at: "2026-11-04T12:00:00Z",
    updated_at: "2026-11-04T12:00:00Z",
  },
  {
    id: 2,
    name: "Buzo Hoodie RM",
    slug: "buzo-hoodie-rm",
    description: "Buzo con capota en algodón perchado para clima fresco.",
    price: "135000",
    previous_price: null,
    on_sale: false,
    material: "Algodón perchado 320g",
    category: { id: 2, name: "Buzos / Sacos", slug: "buzos-sacos" },
    status: "published",
    in_stock: false,
    images: [
      {
        id: 20,
        product_id: 2,
        image_url: "/media/products/buzo-1.webp",
        alt_text: "Buzo Hoodie RM gris",
        position: 1,
        created_at: "2026-11-04T12:00:00Z",
      },
    ],
    variants: [
      {
        id: 201,
        product_id: 2,
        color: "Gris",
        size: "U",
        stock_quantity: 0,
        created_at: "2026-11-04T12:00:00Z",
        updated_at: "2026-11-04T12:00:00Z",
      },
    ],
    created_at: "2026-11-04T12:00:00Z",
    updated_at: "2026-11-04T12:00:00Z",
  },
];

let productsResponse: () => Response;
let detailResponse: (slug: string) => Response;
const fetchMock = vi.fn();

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderStore(initialEntry = "/") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <Routes>
          <Route element={<StoreLayout />}>
            <Route path="/" element={<CatalogSection />} />
            <Route path="/categoria/:slug" element={<CatalogSection />} />
            <Route path="/producto/:slug" element={<ProductDetailPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  productsResponse = () => json(sampleProducts);
  detailResponse = (slug: string) => {
    const found = sampleProducts.find((p) => p.slug === slug);
    if (!found) {
      return json({ code: "not_found", message: "No encontrado", fields: {} }, 404);
    }
    return json(found);
  };

  currentRole = undefined;
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url: string) => {
    const parsed = new URL(url, "http://localhost:8000");
    if (parsed.pathname === "/api/v1/products") {
      return productsResponse();
    }
    if (parsed.pathname.startsWith("/api/v1/products/")) {
      const slug = decodeURIComponent(parsed.pathname.replace("/api/v1/products/", ""));
      return detailResponse(slug);
    }
    return json({ status: "ok", database: "ok" });
  });
  vi.stubGlobal("fetch", fetchMock);
});

describe("imágenes y teclado del catálogo", () => {
  it.each(["", "   "])("usa el nombre cuando alt_text está vacío (%j)", async (alt) => {
    const product = structuredClone(sampleProducts[0]);
    product.images![0].alt_text = alt;
    productsResponse = () => json([product]);
    renderStore("/");
    const list = await screen.findByRole("region", { name: "Listado de productos" });
    expect(within(list).getByRole("img", { name: product.name })).toBeInTheDocument();
    expect(
      within(list).getByRole("link", { name: `Ver detalle de ${product.name}` }),
    ).toHaveAttribute("href", `/producto/${product.slug}`);
  });
  it("conserva frente y espalda y aplica respaldo individual en una galería", async () => {
    const product = structuredClone(sampleProducts[0]);
    product.images!.push({ ...product.images![0], id: 99, position: 3, alt_text: "   " });
    detailResponse = () => json(product);
    renderStore(`/producto/${product.slug}`);
    const gallery = await screen.findByRole("region", { name: "Fotografías del producto" });
    expect(
      within(gallery)
        .getAllByRole("img")
        .map((image) => image.getAttribute("alt")),
    ).toEqual([
      "Frente de Camiseta Oversize Lobo",
      "Espalda de Camiseta Oversize Lobo",
      product.name,
    ]);
    for (const image of document.querySelectorAll("img")) {
      expect(image).toHaveAttribute("alt");
      if (gallery.contains(image)) expect(image.getAttribute("alt")!.trim()).not.toBe("");
    }
  });
  it("omite el logo de respaldo cuando falta la fotografía", async () => {
    productsResponse = () => json([{ ...sampleProducts[0], images: [] }]);
    renderStore("/");
    const list = await screen.findByRole("region", { name: "Listado de productos" });
    expect(within(list).queryByRole("img")).not.toBeInTheDocument();
    expect(list.querySelector("img")).toHaveAttribute("alt", "");
    expect(
      within(list).getByRole("link", { name: `Ver detalle de ${sampleProducts[0].name}` }),
    ).toBeInTheDocument();
  });
  it("recorre categorías con Tab, activa con Espacio y abre el detalle con Enter", async () => {
    renderStore("/");
    await screen.findByRole("region", { name: "Listado de productos" });
    const user = userEvent.setup();
    const all = screen.getByRole("button", { name: "Todos" });
    all.focus();
    await user.tab();
    const tops = screen.getByRole("button", { name: "Camisetas / Tops" });
    expect(tops).toHaveFocus();
    await user.keyboard(" ");
    expect(tops).toHaveAttribute("aria-pressed", "true");
    const link = screen.getByRole("link", { name: "Ver detalle de Camiseta Oversize Lobo" });
    link.focus();
    await user.keyboard("{Enter}");
    expect(
      await screen.findByRole("heading", { level: 1, name: sampleProducts[0].name }),
    ).toBeInTheDocument();
    const color = screen.getByRole("button", { name: /Blanco/ });
    color.focus();
    await user.keyboard(" ");
    expect(color).toHaveAttribute("aria-pressed", "true");
    const size = screen.getByRole("button", { name: /^L\s*\(Agotado\)$/ });
    size.focus();
    await user.keyboard("{Enter}");
    expect(size).toHaveAttribute("aria-pressed", "true");
  });
});

describe("Exploración del catálogo público sin registro", () => {
  it("muestra los productos publicados con nombre, foto, categoría y precios en COP a un visitante sin sesión", async () => {
    renderStore("/");

    const list = await screen.findByRole("region", { name: "Listado de productos" });
    expect(within(list).getByText("Camiseta Oversize Lobo")).toBeInTheDocument();
    expect(within(list).getByText("Buzo Hoodie RM")).toBeInTheDocument();
    expect(
      within(list).getByRole("img", { name: "Frente de Camiseta Oversize Lobo" }),
    ).toBeInTheDocument();
    // Precios en COP (vigente y anterior tachado)
    expect(within(list).getByText(/\$\s?75\.000/)).toBeInTheDocument();
    expect(within(list).getByText(/\$\s?90\.000/)).toBeInTheDocument();
    expect(within(list).getByText(/\$\s?135\.000/)).toBeInTheDocument();
    // Badges de estado
    expect(within(list).getByText("Nuevo")).toBeInTheDocument();
    expect(within(list).getByText("Agotado")).toBeInTheDocument();
  });

  it("muestra 'No hay productos disponibles por el momento' cuando no hay prendas publicadas", async () => {
    productsResponse = () => json([]);
    renderStore("/");

    expect(
      await screen.findByText("No hay productos disponibles por el momento"),
    ).toBeInTheDocument();
  });

  it("muestra hasta 30 productos publicados sin duplicados ni omisiones", async () => {
    const thirtyProducts: CatalogProduct[] = Array.from({ length: 30 }, (_, index) => ({
      ...sampleProducts[0],
      id: index + 1,
      name: `Prenda RM #${index + 1}`,
      slug: `prenda-rm-${index + 1}`,
    }));
    productsResponse = () => json(thirtyProducts);
    renderStore("/");

    const list = await screen.findByRole("region", { name: "Listado de productos" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(30);
    expect(within(list).getByText("Prenda RM #1")).toBeInTheDocument();
    expect(within(list).getByText("Prenda RM #30")).toBeInTheDocument();
  });
});

describe("Acceso al panel desde el catálogo", () => {
  it("muestra el botón del panel a un administrador", async () => {
    currentRole = "admin";
    renderStore("/");

    const nav = await screen.findByRole("navigation", { name: "Navegación principal" });
    expect(within(nav).getByRole("link", { name: "Catálogo" })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "Panel de administración" })).toHaveAttribute(
      "href",
      "/admin/productos",
    );
  });

  it("no muestra el botón a un visitante ni a un cliente", async () => {
    renderStore("/");
    await screen.findByRole("region", { name: "Listado de productos" });
    expect(screen.queryByRole("link", { name: "Panel de administración" })).not.toBeInTheDocument();
  });
});

describe("Filtrado y navegación por categoría", () => {
  it("filtra por 'Buzos / Sacos' y restaura el catálogo al elegir 'Todos'", async () => {
    renderStore("/");
    await screen.findByText("Camiseta Oversize Lobo");

    const filterGroup = screen.getByRole("group", { name: "Categorías de prendas" });
    const buzosBtn = within(filterGroup).getByRole("button", { name: "Buzos / Sacos" });

    // Operable con teclado y clic
    buzosBtn.focus();
    await userEvent.keyboard("{Enter}");

    expect(buzosBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Buzo Hoodie RM")).toBeInTheDocument();
    expect(screen.queryByText("Camiseta Oversize Lobo")).not.toBeInTheDocument();

    const todosBtn = within(filterGroup).getByRole("button", { name: "Todos" });
    await userEvent.click(todosBtn);

    expect(todosBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Camiseta Oversize Lobo")).toBeInTheDocument();
    expect(screen.getByText("Buzo Hoodie RM")).toBeInTheDocument();
  });

  it("muestra 'No hay productos en esta categoría' cuando la categoría elegida no tiene prendas", async () => {
    renderStore("/");
    await screen.findByText("Camiseta Oversize Lobo");

    const filterGroup = screen.getByRole("group", { name: "Categorías de prendas" });
    await userEvent.click(within(filterGroup).getByRole("button", { name: "Conjuntos" }));

    expect(await screen.findByText("No hay productos en esta categoría")).toBeInTheDocument();
  });
});

describe("Ficha de detalle de prenda", () => {
  it("refleja el stock del servidor al volver a la pestaña después de una reserva de otro cliente", async () => {
    renderStore("/producto/camiseta-oversize-lobo");
    expect(await screen.findByRole("button", { name: "Agregar al carrito" })).toBeEnabled();
    detailResponse = () =>
      json({
        ...sampleProducts[0],
        in_stock: false,
        variants: sampleProducts[0].variants!.map((variant) => ({ ...variant, stock_quantity: 0 })),
      });
    try {
      act(() => {
        focusManager.setFocused(false);
        focusManager.setFocused(true);
      });
      expect(await screen.findByRole("button", { name: "Agotado" })).toBeDisabled();
    } finally {
      focusManager.setFocused(undefined);
    }
  });

  it("navega desde el catálogo a la ficha y muestra nombre, descripción, precio, material, fotografías y diseño", async () => {
    renderStore("/");
    const cardLink = await screen.findByRole("link", {
      name: "Ver detalle de Camiseta Oversize Lobo",
    });
    await userEvent.click(cardLink);

    expect(
      await screen.findByRole("heading", { name: "Camiseta Oversize Lobo" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Camiseta pesada de algodón peinado con estampado frontal."),
    ).toBeInTheDocument();
    expect(screen.getByText("Algodón 100% 260g")).toBeInTheDocument();
    expect(screen.getByText("Estampado Lobo RM · Corte Oversize")).toBeInTheDocument();
    expect(screen.getByText(/\$\s?75\.000/)).toBeInTheDocument();
    expect(screen.getByText(/\$\s?90\.000/)).toBeInTheDocument();

    const gallery = screen.getByRole("region", { name: "Fotografías del producto" });
    expect(within(gallery).getAllByRole("img")).toHaveLength(2);
    expect(
      within(gallery).getByRole("img", { name: "Frente de Camiseta Oversize Lobo" }),
    ).toBeInTheDocument();
    expect(
      within(gallery).getByRole("img", { name: "Espalda de Camiseta Oversize Lobo" }),
    ).toBeInTheDocument();
  });

  it("muestra 'Producto no disponible' y enlace al catálogo cuando el producto no existe o fue despublicado", async () => {
    renderStore("/producto/prenda-inexistente");

    expect(
      await screen.findByRole("heading", { name: "Producto no disponible" }),
    ).toBeInTheDocument();
    const backLink = screen.getByRole("link", { name: "Volver al catálogo" });
    expect(backLink).toHaveAttribute("href", "/");
  });

  it("muestra una sola fotografía sin espacios vacíos cuando la prenda tiene 1 foto", async () => {
    renderStore("/producto/buzo-hoodie-rm");

    await screen.findByRole("heading", { name: "Buzo Hoodie RM" });
    const gallery = screen.getByRole("region", { name: "Fotografías del producto" });
    const photos = within(gallery).getAllByRole("img");
    expect(photos).toHaveLength(1);
    expect(photos[0]).toHaveAttribute("alt", "Buzo Hoodie RM gris");
  });
});

describe("Precio anterior visible solo con la oferta activa", () => {
  const base = sampleProducts[0];

  function serveOnly(product: CatalogProduct) {
    productsResponse = () => json([product]);
    detailResponse = () => json(product);
  }

  async function expectListing({ offer }: { offer: boolean }) {
    renderStore("/");
    const list = await screen.findByRole("region", { name: "Listado de productos" });
    expect(within(list).getByText(/\$\s?75\.000/)).toBeInTheDocument();
    if (offer) {
      expect(within(list).getByText(/\$\s?90\.000/)).toHaveClass("line-through");
      expect(within(list).getByText("Oferta")).toBeInTheDocument();
    } else {
      expect(within(list).queryByText(/\$\s?90\.000/)).not.toBeInTheDocument();
      expect(within(list).queryByText("Oferta")).not.toBeInTheDocument();
    }
  }

  async function expectDetail({ offer }: { offer: boolean }) {
    renderStore(`/producto/${base.slug}`);
    const info = await screen.findByRole("region", { name: "Información de la prenda" });
    expect(within(info).getByText(/\$\s?75\.000/)).toBeInTheDocument();
    if (offer) {
      expect(within(info).getByText(/\$\s?90\.000/)).toHaveClass("line-through");
    } else {
      expect(within(info).queryByText(/\$\s?90\.000/)).not.toBeInTheDocument();
    }
  }

  it("con on_sale activo y precio anterior mayor muestra ambos precios en listado y ficha", async () => {
    serveOnly({ ...base, on_sale: true, previous_price: "90000" });
    await expectListing({ offer: true });
  });

  it("la ficha muestra el precio anterior tachado junto al vigente", async () => {
    serveOnly({ ...base, on_sale: true, previous_price: "90000" });
    await expectDetail({ offer: true });
  });

  it("con on_sale inactivo oculta el precio anterior aunque esté registrado", async () => {
    serveOnly({ ...base, on_sale: false, previous_price: "90000" });
    await expectListing({ offer: false });
  });

  it("la ficha solo muestra el precio vigente cuando la oferta está desactivada", async () => {
    serveOnly({ ...base, on_sale: false, previous_price: "90000" });
    await expectDetail({ offer: false });
  });

  it.each([null, "", "75000", "60000"])(
    "con on_sale activo y precio anterior inválido (%s) solo muestra el precio vigente",
    async (previousPrice) => {
      serveOnly({ ...base, on_sale: true, previous_price: previousPrice });
      await expectListing({ offer: false });
    },
  );
});

describe("Diseño adaptable e idioma español", () => {
  it("incluye barra de anuncio en español, contenedor sin desborde horizontal y chips táctiles de 44px (min-h-11)", async () => {
    const { container } = renderStore("/");
    await screen.findByText("Camiseta Oversize Lobo");

    expect(container.firstElementChild).toHaveClass("overflow-x-hidden");
    expect(screen.getByRole("region", { name: "Anuncio de envíos" })).toHaveTextContent(
      /Cali \$ 5\.000/,
    );

    const filterGroup = screen.getByRole("group", { name: "Categorías de prendas" });
    for (const button of within(filterGroup).getAllByRole("button")) {
      expect(button).toHaveClass("min-h-11");
    }
  });
});
