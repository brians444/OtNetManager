import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const login = vi.fn();
const loginTwoFactor = vi.fn();

vi.mock("@/lib/services", () => ({
  authService: {
    login: (...args: unknown[]) => login(...args),
    loginTwoFactor: (...args: unknown[]) => loginTwoFactor(...args),
  },
}));

// Las claves de traduccion como texto: los tests no dependen del idioma
vi.mock("@/i18n/i18n-provider", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

vi.mock("@/lib/config", () => ({ getApiUrl: () => "https://backend:8006" }));

async function renderLogin() {
  const { default: LoginPage } = await import("@/app/login/page");
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <LoginPage />
    </QueryClientProvider>,
  );
}

function submitPassword() {
  fireEvent.change(screen.getByLabelText("login.username"), { target: { value: "admin" } });
  fireEvent.change(screen.getByLabelText("login.password"), { target: { value: "secreta123" } });
  fireEvent.click(screen.getByRole("button", { name: "login.signIn" }));
}

beforeEach(() => {
  login.mockReset();
  loginTwoFactor.mockReset();
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ version: "2.4.0" }) }));
  // Evita la navegacion real de jsdom al terminar el login
  Object.defineProperty(window, "location", { configurable: true, value: { href: "/login" } });
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("LoginPage", () => {
  it("sin doble factor guarda la sesion directamente", async () => {
    login.mockResolvedValue({
      two_factor_required: false, access_token: "acc", refresh_token: "ref", token_type: "bearer",
    });
    await renderLogin();
    submitPassword();

    await waitFor(() => expect(localStorage.getItem("access_token")).toBe("acc"));
    expect(window.location.href).toBe("/devices");
    expect(screen.queryByLabelText("login.twoFactorCode")).toBeNull();
  });

  it("con doble factor pide el codigo y recien ahi guarda la sesion", async () => {
    login.mockResolvedValue({ two_factor_required: true, two_factor_token: "paso-2" });
    loginTwoFactor.mockResolvedValue({ access_token: "acc", refresh_token: "ref", token_type: "bearer" });
    await renderLogin();
    submitPassword();

    const codeInput = await screen.findByLabelText("login.twoFactorCode");
    expect(localStorage.getItem("access_token")).toBeNull();
    expect(screen.getByText("login.lostDevice")).toBeTruthy();

    const verify = screen.getByRole("button", { name: "login.verify" }) as HTMLButtonElement;
    fireEvent.change(codeInput, { target: { value: "12a3" } });
    expect(verify.disabled).toBe(true); // menos de 6 digitos; la letra se descarta

    fireEvent.change(codeInput, { target: { value: "123 456" } });
    fireEvent.click(verify);

    await waitFor(() => expect(localStorage.getItem("access_token")).toBe("acc"));
    expect(loginTwoFactor).toHaveBeenCalledWith("paso-2", "123456");
  });

  it("explica como recuperar el acceso si el servidor no puede verificar el codigo", async () => {
    login.mockResolvedValue({ two_factor_required: true, two_factor_token: "paso-2" });
    loginTwoFactor.mockRejectedValue({ response: { status: 409, data: { detail: "two_factor_unavailable" } } });
    await renderLogin();
    submitPassword();

    fireEvent.change(await screen.findByLabelText("login.twoFactorCode"), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "login.verify" }));
    expect(await screen.findByText("login.twoFactorUnavailable")).toBeTruthy();
  });

  it("un codigo incorrecto muestra el error y Volver regresa a la contrasena", async () => {
    login.mockResolvedValue({ two_factor_required: true, two_factor_token: "paso-2" });
    loginTwoFactor.mockRejectedValue({ response: { status: 401, data: {} } });
    await renderLogin();
    submitPassword();

    fireEvent.change(await screen.findByLabelText("login.twoFactorCode"), { target: { value: "000000" } });
    fireEvent.click(screen.getByRole("button", { name: "login.verify" }));
    expect(await screen.findByText("login.invalidCode")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "login.back" }));
    expect(await screen.findByLabelText("login.password")).toBeTruthy();
    expect(screen.queryByLabelText("login.twoFactorCode")).toBeNull();
  });
});
