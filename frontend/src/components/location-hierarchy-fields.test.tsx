import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const createLocation = vi.fn();

vi.mock("@/lib/services", () => ({
  locationService: { createLocation: (...a: unknown[]) => createLocation(...a) },
  sectorService: { createSector: vi.fn() },
  instalacionService: { createInstalacion: vi.fn() },
}));

afterEach(() => {
  cleanup();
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

});
