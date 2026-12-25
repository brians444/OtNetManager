import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { TenantSelector } from "@/components/tenant-selector";
import { onTenantChangedElsewhere } from "@/lib/session";
import { fakeJwt } from "@/test/tokens";
import { CurrentUser } from "@/types";

const getMyTenants = vi.fn();

vi.mock("@/lib/services", () => ({ authService: { getMyTenants: () => getMyTenants() } }));
vi.mock("@/i18n/i18n-provider", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

const user = { id: 1, tenant: { id: 1, name: "Aceros" } } as CurrentUser;

afterEach(cleanup);

describe("TenantSelector", () => {
  it("con una sola empresa muestra el nombre, sin selector", async () => {
    getMyTenants.mockResolvedValue([{ id: 1, name: "Aceros" }]);
    render(<TenantSelector user={user} />);
    await waitFor(() => expect(getMyTenants).toHaveBeenCalled());
    expect(screen.getByText("Aceros")).toBeTruthy();
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("con varias permite elegir", async () => {
    getMyTenants.mockResolvedValue([{ id: 1, name: "Aceros" }, { id: 2, name: "Quimica" }]);
    render(<TenantSelector user={user} />);
    expect(await screen.findByRole("combobox")).toBeTruthy();
  });
});

describe("onTenantChangedElsewhere", () => {
  const change = (oldTenant: number, newTenant: number) =>
    window.dispatchEvent(new StorageEvent("storage", {
      key: "access_token",
      oldValue: fakeJwt(600, { tenant: oldTenant }),
      newValue: fakeJwt(600, { tenant: newTenant }),
    }));

  it("avisa solo si otra pestaña cambio de empresa, no al renovar el token", () => {
    const callback = vi.fn();
    const stop = onTenantChangedElsewhere(callback);
    change(1, 1);
    expect(callback).not.toHaveBeenCalled();
    change(1, 2);
    expect(callback).toHaveBeenCalledTimes(1);
    stop();
    change(2, 1);
    expect(callback).toHaveBeenCalledTimes(1);
  });
});
