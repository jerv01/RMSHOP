import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { env, instagramProfileUrl } from "@/shared/lib/env";
import { StoreLayout } from "./StoreLayout";

vi.mock("@clerk/react", () => ({ useUser: () => ({ user: { publicMetadata: {} } }) }));
vi.mock("@/features/auth/SessionControls", () => ({ SessionControls: () => null }));
vi.mock("@/features/cart/CartCounter", () => ({ CartCounter: () => null }));
vi.mock("@/features/chatbot/ChatWidget", () => ({ ChatWidget: () => null }));
const original = env.instagramUrl;
afterEach(() => {
  env.instagramUrl = original;
});
function store(path = "/") {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route element={<StoreLayout />}>
          <Route path="*" element={<p>Contenido de prueba de la tienda</p>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

describe("configuración de Instagram", () => {
  it.each([
    undefined,
    "",
    "  ",
    "http://instagram.com/test_fixture/",
    "https://instagram.com.evil.test/test_fixture/",
    "https://evil.test/",
    "javascript:alert(1)",
    "https://user:pass@instagram.com/test_fixture/",
    "https://instagram.com/",
    "https://instagram.com/accounts/",
    "https://instagram.com/p/123/",
    "https://instagram.com/test_fixture/?redirect=evil",
    "https://instagram.com:444/test_fixture/",
  ])("oculta una URL ausente o inválida: %s", (value) => {
    expect(instagramProfileUrl(value)).toBeNull();
    env.instagramUrl = instagramProfileUrl(value);
    store();
    expect(screen.queryByRole("link", { name: "Instagram de RM" })).not.toBeInTheDocument();
  });
  it.each([
    "/",
    "/categoria/prueba",
    "/producto/prueba",
    "/ingresar",
    "/registro",
    "/login",
    "/terminos",
    "/garantias",
    "/datos-personales",
    "/pagina-inexistente",
  ])("ofrece el enlace seguro en el layout público (%s)", (path) => {
    // Perfil oficial confirmado por la clienta.
    env.instagramUrl = instagramProfileUrl("https://www.instagram.com/rm_2024w/");
    store(path);
    const link = screen.getByRole("link", { name: "Instagram de RM" });
    expect(link).toHaveTextContent("Instagram");
    expect(link).toHaveAccessibleName("Instagram de RM");
    const icon = link.querySelector("svg");
    expect(icon).toHaveAttribute("aria-hidden", "true");
    expect(icon).toHaveAttribute("focusable", "false");
    expect(icon).toHaveAttribute("width", "16");
    expect(icon).toHaveAttribute("height", "16");
    expect(icon).not.toHaveAttribute("tabindex");
    expect(link.querySelector("title")).not.toBeInTheDocument();
    expect(link).toHaveAttribute("href", "https://www.instagram.com/rm_2024w/");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getAllByRole("contentinfo")).toHaveLength(1);
    expect(screen.getByRole("main")).toHaveTextContent("Contenido de prueba de la tienda");
  });
  it("permite enfocar el enlace de Instagram con Tab sin enfocar el ícono", async () => {
    env.instagramUrl = instagramProfileUrl("https://www.instagram.com/rm_2024w/");
    store();
    const user = userEvent.setup();
    const link = screen.getByRole("link", { name: "Instagram de RM" });
    for (let count = 0; count < 12 && document.activeElement !== link; count++) await user.tab();
    expect(link).toHaveFocus();
    expect(link).toHaveAccessibleName("Instagram de RM");
    await user.tab({ shift: true });
    expect(screen.getByRole("link", { name: "Política de garantías" })).toHaveFocus();
  });
  it("comienza la tabulación con el salto de contenido y conserva un nombre funcional para el logo decorativo", async () => {
    store();
    const user = userEvent.setup();
    await user.tab();
    expect(screen.getByRole("link", { name: "Saltar al contenido" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("link", { name: "RM Shop" })).toHaveFocus();
    const image = screen.getByRole("link", { name: "RM Shop" }).querySelector("img");
    expect(image).toHaveAttribute("alt", "");
    await user.tab();
    expect(screen.getByRole("link", { name: "Catálogo" })).toHaveFocus();
    await user.tab({ shift: true });
    expect(screen.getByRole("link", { name: "RM Shop" })).toHaveFocus();
  });
});
