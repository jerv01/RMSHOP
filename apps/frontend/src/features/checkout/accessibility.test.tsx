import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/shared/api/client";
import { CheckoutPage } from "./CheckoutPage";
import { PaymentMethodForm } from "./PaymentMethodForm";

const mocks = vi.hoisted(() => ({
  create: vi.fn(),
  pay: vi.fn(),
  submit: vi.fn(),
}));
vi.mock("@/features/cart/api", () => ({
  useCart: () => ({
    data: {
      total_price: "50000",
      items: [{ id: 1, product_name: "Prenda de prueba", quantity: 1, subtotal: "50000" }],
    },
    isPending: false,
  }),
}));
vi.mock("@/features/orders/api", async (original) => ({
  ...(await original<object>()),
  useCreateCheckoutOrder: () => ({ mutateAsync: mocks.create, isPending: false }),
  useStartOrderPayment: () => ({ mutateAsync: mocks.pay, isPending: false }),
  usePseBanks: () => ({
    data: [{ id: "test-bank", description: "Banco de prueba" }],
    isPending: false,
  }),
}));
vi.mock("@mercadopago/sdk-react", () => ({
  initMercadoPago: vi.fn(),
  CardPayment: ({ onSubmit }: { onSubmit: (data: object) => Promise<void> }) => (
    <button onClick={() => void onSubmit({ token: "test-token", payment_method_id: "debvisa" })}>
      Validar con Brick simulado
    </button>
  ),
}));
vi.mock("@/shared/lib/env", () => ({
  env: { apiUrl: "http://localhost:8000", mercadopagoPublicKey: "test-key" },
}));

function checkout() {
  return render(
    <MemoryRouter>
      <CheckoutPage />
    </MemoryRouter>,
  );
}
function payment() {
  return render(
    <MemoryRouter>
      <PaymentMethodForm busy={false} totalAmount={50000} onSubmit={mocks.submit} />
    </MemoryRouter>,
  );
}
function field(name: string) {
  return screen.getByRole("textbox", { name: new RegExp(`^${name}`) });
}
function expectError(control: HTMLElement, message: RegExp) {
  expect(control).toHaveAttribute("aria-invalid", "true");
  const id = control.getAttribute("aria-describedby")!;
  expect(document.getElementById(id)).toHaveTextContent(message);
  expect(document.getElementById(id)).toHaveAttribute("role", "alert");
}
async function validShipping() {
  const user = userEvent.setup();
  await user.type(field("Dirección de entrega"), "Calle de prueba 10");
  await user.type(field("Nombre de quien recibe"), "Persona de prueba");
  await user.type(field("Teléfono de contacto"), "3001234567");
  return user;
}

beforeEach(() => vi.clearAllMocks());

describe("HU-63: errores accesibles de envío", () => {
  it("marca todos los errores en menos de un segundo sin crear un pedido", async () => {
    checkout();
    const start = performance.now();
    await userEvent.click(screen.getByRole("button", { name: "Validar con Brick simulado" }));
    expectError(field("Dirección de entrega"), /Ingresa la dirección/);
    expectError(field("Nombre de quien recibe"), /Ingresa el nombre/);
    expectError(field("Teléfono de contacto"), /teléfono.*válido/);
    const elapsed = performance.now() - start;
    console.info(
      `HU-63 envío: ${elapsed.toFixed(1)} ms desde activación hasta errores renderizados (JSDOM)`,
    );
    expect(elapsed).toBeLessThanOrEqual(1000);
    expect(mocks.create).not.toHaveBeenCalled();
    expect(mocks.pay).not.toHaveBeenCalled();
  });
  it("corrige un campo de forma independiente y conserva los valores correctos", async () => {
    checkout();
    await userEvent.type(field("Nombre de quien recibe"), "Persona de prueba");
    await userEvent.click(screen.getByRole("button", { name: "Validar con Brick simulado" }));
    expect(field("Nombre de quien recibe")).toHaveAttribute("aria-invalid", "false");
    await userEvent.type(field("Dirección de entrega"), "Calle 10");
    expect(field("Dirección de entrega")).toHaveAttribute("aria-invalid", "false");
    expectError(field("Teléfono de contacto"), /teléfono/);
    expect(field("Nombre de quien recibe")).toHaveValue("Persona de prueba");
    expect(mocks.create).not.toHaveBeenCalled();
  });
  it("asocia simultáneamente errores del backend a sus controles sin iniciar el pago", async () => {
    mocks.create.mockRejectedValue(
      new ApiError(400, "validation_error", "Revisa tus datos.", {
        address_line: ["Verifica el número de la dirección."],
        phone: ["Ingresa un teléfono válido."],
      }),
    );
    checkout();
    const user = await validShipping();
    await user.click(screen.getByRole("button", { name: "Validar con Brick simulado" }));
    await waitFor(() => expectError(field("Dirección de entrega"), /Verifica el número/));
    expectError(field("Teléfono de contacto"), /teléfono válido/);
    expect(field("Nombre de quien recibe")).toHaveValue("Persona de prueba");
    expect(mocks.create).toHaveBeenCalledTimes(1);
    expect(mocks.pay).not.toHaveBeenCalled();
  });
  it.each([
    [new ApiError(0, "network_error", "Failed to fetch"), /Revisa tu conexión/],
    [
      new ApiError(500, "internal_error", "Traceback password=secreto", { phone: ["SQL secreto"] }),
      /Intenta de nuevo/,
    ],
  ])("muestra errores de servidor o red comprensibles (%s)", async (error, expected) => {
    mocks.create.mockRejectedValue(error);
    checkout();
    const user = await validShipping();
    await user.click(screen.getByRole("button", { name: "Validar con Brick simulado" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(expected));
    expect(document.body).not.toHaveTextContent(/Traceback|secreto|Failed to fetch/);
    expect(field("Dirección de entrega")).toHaveValue("Calle de prueba 10");
    expect(mocks.pay).not.toHaveBeenCalled();
  });
  it("valida también envío cuando PSE tiene sus propios campos inválidos", async () => {
    checkout();
    await userEvent.click(screen.getByRole("radio", { name: /PSE/ }));
    await userEvent.click(screen.getByRole("button", { name: "Continuar al banco por PSE" }));
    expectError(field("Dirección de entrega"), /Ingresa/);
    expectError(field("Número de documento"), /documento válido/);
    expect(mocks.create).not.toHaveBeenCalled();
  });
});

describe("HU-62b y HU-63: PSE", () => {
  it("selecciona el medio con flechas y Espacio y recorre el formulario por teclado", async () => {
    payment();
    const user = userEvent.setup();
    await user.tab();
    expect(screen.getByRole("radio", { name: /Tarjeta débito/ })).toHaveFocus();
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("radio", { name: /PSE/ })).toBeChecked();
    await user.tab();
    expect(screen.getByRole("combobox", { name: /Banco o billetera/ })).toHaveFocus();
    await user.tab({ shift: true });
    await user.keyboard("{ArrowLeft} ");
    expect(screen.getByRole("radio", { name: /Tarjeta débito/ })).toBeChecked();
    expect(screen.queryByRole("textbox", { name: /Número de documento/ })).not.toBeInTheDocument();
  });
  it("muestra errores simultáneos, permite borrar un valor prellenado y mide la latencia local", async () => {
    payment();
    const user = userEvent.setup();
    await user.click(screen.getByRole("radio", { name: /PSE/ }));
    await user.clear(field("Código postal"));
    await user.clear(field("Barrio"));
    const start = performance.now();
    await user.click(screen.getByRole("button", { name: "Continuar al banco por PSE" }));
    for (const name of [
      "Nombre del titular",
      "Apellido del titular",
      "Número de documento",
      "Teléfono celular",
      "Código postal",
      "Barrio",
    ])
      expectError(field(name), /Ingresa/);
    const elapsed = performance.now() - start;
    console.info(`HU-63 PSE: ${elapsed.toFixed(1)} ms hasta errores renderizados (JSDOM)`);
    expect(elapsed).toBeLessThanOrEqual(1000);
    await user.type(field("Número de documento"), "12345678");
    expect(field("Número de documento")).toHaveAttribute("aria-invalid", "false");
    expectError(field("Barrio"), /Ingresa/);
    expect(mocks.submit).not.toHaveBeenCalled();
  });
  it("vincula los errores de campos de pago del servidor", async () => {
    render(
      <MemoryRouter>
        <PaymentMethodForm
          busy={false}
          totalAmount={50000}
          onSubmit={mocks.submit}
          serverFieldErrors={{ identification_number: "Verifica tu documento." }}
        />
      </MemoryRouter>,
    );
    await userEvent.click(screen.getByRole("radio", { name: /PSE/ }));
    expectError(field("Número de documento"), /Verifica tu documento/);
  });
});
