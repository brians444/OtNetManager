import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { fakeJwt } from "@/test/tokens";

const replace = vi.fn();
const getMe = vi.fn();
let pathname = "/devices";

vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ replace }),
}));

vi.mock("@/lib/services", () => ({
  authService: { getMe: () => getMe() },
}));

/** AuthGuard recuerda a nivel de modulo que la sesion ya se valido en esta
 * carga de pagina: cada test importa una copia nueva. */
async function renderGuard() {
  vi.resetModules();
  const { AuthGuard } = await import("@/components/auth-guard");
  return render(
    <AuthGuard>
      <p>contenido protegido</p>
    </AuthGuard>,
  );
}

function storeSession(accessExp = 600, refreshExp = 3600) {
  localStorage.setItem("access_token", fakeJwt(accessExp));
  localStorage.setItem("refresh_token", fakeJwt(refreshExp));
}

beforeEach(() => {
  pathname = "/devices";
  replace.mockReset();
  getMe.mockReset();
});

afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe("AuthGuard", () => {
  it("muestra /login sin pedir sesion", async () => {
    pathname = "/login";
    await renderGuard();
    expect(await screen.findByText("contenido protegido")).toBeTruthy();
    expect(getMe).not.toHaveBeenCalled();
    expect(replace).not.toHaveBeenCalled();
  });

  it("sin token redirige al login sin consultar al backend", async () => {
    await renderGuard();
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login"));
    expect(getMe).not.toHaveBeenCalled();
    expect(screen.queryByText("contenido protegido")).toBeNull();
  });

  it("con tokens vencidos limpia la sesion y redirige", async () => {
    storeSession(-60, -1);
    await renderGuard();
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login"));
    expect(localStorage.getItem("access_token")).toBeNull();
    expect(getMe).not.toHaveBeenCalled();
  });

  it("no muestra nada hasta que el backend confirma la sesion", async () => {
    storeSession();
    let resolve!: () => void;
    getMe.mockReturnValue(new Promise<void>((r) => { resolve = r; }));

    await renderGuard();
    expect(screen.queryByText("contenido protegido")).toBeNull();

    resolve();
    expect(await screen.findByText("contenido protegido")).toBeTruthy();
    expect(replace).not.toHaveBeenCalled();
  });

  it("con el backend inaccesible redirige al login y conserva la sesion", async () => {
    storeSession();
    getMe.mockRejectedValue(new Error("Network Error"));

    await renderGuard();
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login"));
    expect(screen.queryByText("contenido protegido")).toBeNull();
    expect(localStorage.getItem("access_token")).not.toBeNull();
  });

  it.each([401, 403])("si el backend rechaza la sesion (%i) la borra", async (status) => {
    storeSession();
    getMe.mockRejectedValue({ response: { status } });

    await renderGuard();
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login"));
    expect(localStorage.getItem("access_token")).toBeNull();
    expect(localStorage.getItem("refresh_token")).toBeNull();
  });

  it("valida la sesion una sola vez por carga de pagina", async () => {
    storeSession();
    getMe.mockResolvedValue({ username: "admin" });
    vi.resetModules();
    const { AuthGuard } = await import("@/components/auth-guard");

    const first = render(<AuthGuard><p>uno</p></AuthGuard>);
    expect(await screen.findByText("uno")).toBeTruthy();
    first.unmount();

    // Navegacion interna: el guard se vuelve a montar con el mismo modulo
    render(<AuthGuard><p>dos</p></AuthGuard>);
    expect(await screen.findByText("dos")).toBeTruthy();
    expect(getMe).toHaveBeenCalledTimes(1);
  });

  it("con doble factor obligatorio sin activar lleva a Seguridad", async () => {
    storeSession();
    getMe.mockResolvedValue({ username: "op", two_factor_required: true, totp_enabled: false });
    await renderGuard();

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/security"));
    expect(screen.queryByText("contenido protegido")).toBeNull();
  });

  it("en Seguridad deja configurarlo, y al activarlo libera el resto", async () => {
    storeSession();
    pathname = "/security";
    getMe.mockResolvedValue({ username: "op", two_factor_required: true, totp_enabled: false });
    vi.resetModules();
    const guard = await import("@/components/auth-guard");

    const security = render(<guard.AuthGuard><p>seguridad</p></guard.AuthGuard>);
    expect(await screen.findByText("seguridad")).toBeTruthy();
    security.unmount();

    guard.markTwoFactorConfigured();
    pathname = "/devices";
    render(<guard.AuthGuard><p>dispositivos</p></guard.AuthGuard>);
    expect(await screen.findByText("dispositivos")).toBeTruthy();
    expect(replace).not.toHaveBeenCalled();
  });

  it("con doble factor obligatorio ya activo no redirige", async () => {
    storeSession();
    getMe.mockResolvedValue({ username: "op", two_factor_required: true, totp_enabled: true });
    await renderGuard();
    expect(await screen.findByText("contenido protegido")).toBeTruthy();
    expect(replace).not.toHaveBeenCalled();
  });
});
