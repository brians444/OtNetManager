import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const createLocation = vi.fn();
let permissions: string[] = ["location_manage"];

vi.mock("@/lib/services", () => ({
  locationService: { createLocation: (...a: unknown[]) => createLocation(...a) },
  sectorService: { createSector: vi.fn() },
  instalacionService: { createInstalacion: vi.fn() },
  roleService: {
    getMyPermissions: async () => ({ user_id: 2, username: "op", is_admin: false, permissions }),
  },
}));

afterEach(() => {
  cleanup();
  permissions = ["location_manage"];
});

async function renderFields(onSubmit = vi.fn()) {
  const { LocationHierarchyFields } = await import("@/components/location-hierarchy-fields");
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <form onSubmit={onSubmit}>
        <LocationHierarchyFields
          value={{ location_id: null, sector_id: null, instalacion_id: null }}
          onChange={() => {}}
          locations={[]}
          sectors={[]}
          instalaciones={[]}
        />
      </form>
    </QueryClientProvider>,
  );
}

describe("LocationHierarchyFields", () => {
  it("crear una ubicacion desde el modal no envia el formulario del dispositivo", async () => {
    createLocation.mockResolvedValue({ id: 9, name: "Planta Norte" });
    const deviceSubmit = vi.fn((e: { preventDefault: () => void }) => e.preventDefault());
    await renderFields(deviceSubmit);

    fireEvent.click(await screen.findByTitle("Nueva ubicación"));
    const modal = screen.getByText("Nueva Ubicación").parentElement!;
    fireEvent.change(modal.querySelector("input")!, { target: { value: "Planta Norte" } });
    fireEvent.submit(modal.querySelector("form")!);

    await waitFor(() => expect(createLocation).toHaveBeenCalled());
    expect(deviceSubmit).not.toHaveBeenCalled();
  });

  it("sin permiso location_manage no ofrece crear ubicaciones", async () => {
    permissions = ["device_create"];
    await renderFields();
    await new Promise((r) => setTimeout(r, 50)); // deja resolver la consulta de permisos
    expect(screen.queryByTitle("Nueva ubicación")).toBeNull();
    expect(screen.queryByTitle("Nueva locación")).toBeNull();
    expect(screen.queryByTitle("Nueva instalación")).toBeNull();
  });
});
