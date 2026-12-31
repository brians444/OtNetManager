import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/i18n/i18n-provider";
import { collectorService, locationService, subnetService } from "@/lib/services";
import { Collector, CollectorInput } from "@/types";
import CollectorsPage from "./page";

vi.mock("@/components/admin-guard", () => ({
  AdminGuard: ({ children }: { children: React.ReactNode }) => children,
}));

const collector = (fields: Partial<Collector>): Collector => ({
  id: 1, name: "Norte", location_id: 1, location_name: "Planta", status: "connected",
  last_seen_at: null, version: "0.6.0", platform: "windows x86_64", hostname: "SRV", os: "Windows",
  ip_addresses: ["10.20.0.5"], denied_count: 0, last_error: null, coverage: "location",
  subnets: [], target_count: 0, relay_address: null, relays: [], paused: false, relay_paused: false, ...fields,
});

let list: Collector[];
let client: QueryClient;

const open = async () => {
  client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <I18nProvider><CollectorsPage /></I18nProvider>
    </QueryClientProvider>,
  );
  await screen.findByText("Norte");
};
const refresh = () => client.invalidateQueries({ queryKey: ["collectors"] });
const dialog = () => within(screen.getAllByRole("dialog").at(-1)!);

describe("relay desde la web", () => {
  afterEach(cleanup);
  beforeEach(() => {
    vi.restoreAllMocks();
    list = [collector({})];
    vi.spyOn(collectorService, "list").mockImplementation(async () => list);
    vi.spyOn(locationService, "getLocations").mockResolvedValue([]);
    vi.spyOn(subnetService, "getSubnets").mockResolvedValue([]);
  });

  it("guía la activación y avisa sola cuando quedó activo", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Usar como relay" }));
    expect(dialog().getByText(".\\collector.exe relay 10.20.0.5:8007")).toBeTruthy();
    expect(dialog().queryByText(/collector-linux/)).toBeNull(); // informó que es Windows
    fireEvent.change(dialog().getByLabelText("IP de este equipo"), { target: { value: "0.0.0.0" } });
    expect(dialog().getByRole("alert")).toBeTruthy();
    expect(dialog().queryByText(/relay 0/)).toBeNull();

    list = [collector({ relay_address: "10.20.0.5:8007" })];
    await refresh();
    expect(await dialog().findByText("Activo: escucha en 10.20.0.5:8007")).toBeTruthy();
  });

  it.each([
    [{ version: "0.5.0" }, /actualizarlo a la 0.6/],
    [{ status: "pending" as const, version: null }, /completar el alta/],
  ])("dice qué falta antes de activarlo: %j", async (fields, text) => {
    list = [collector(fields)];
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Usar como relay" }));
    expect(dialog().getByText(text)).toBeTruthy();
    expect(dialog().queryByText(/collector\.exe/)).toBeNull();
  });

  it("pausa y reanuda el colector y su relay", async () => {
    list = [collector({ relay_address: "10.20.0.5:8007" })];
    const pause = vi.spyOn(collectorService, "pause").mockImplementation(async (_id, data) => {
      list = [{ ...list[0], ...data }];
      return list[0];
    });
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Pausar" }));
    expect(pause).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Pausar" }));
    fireEvent.click(await screen.findByRole("button", { name: "Reanudar" })); // sin confirmar
    expect(screen.getByText("Pausado")).toBeTruthy();
    await screen.findByRole("button", { name: "Pausar" });
    expect(confirm).toHaveBeenCalledTimes(2);

    fireEvent.click(screen.getByRole("button", { name: "Relay activo" }));
    fireEvent.click(dialog().getByRole("button", { name: "Pausar el relay" }));
    expect(await dialog().findByText("En pausa: nadie sale por acá")).toBeTruthy();
    expect(pause.mock.calls).toEqual([
      [1, { paused: true }], [1, { paused: false }], [1, { relay_paused: true }]]);
  });

  it("al cambiar la salida de uno ya dado de alta muestra qué ejecutar", async () => {
    const south = collector({ id: 2, name: "Sur" });
    list = [collector({}), south];
    const update = vi.spyOn(collectorService, "update").mockImplementation(
      async (_id: number, data: CollectorInput) => {
        const saved = { ...south, relays: data.relay_ids.map((id) => ({
          id, name: "Norte", reference: null, in_use: false })) };
        list = [list[0], saved];
        return saved;
      });
    await open();
    fireEvent.click(screen.getAllByRole("button", { name: "Editar" })[1]);
    fireEvent.click(screen.getByRole("radio", { name: /A través de otro colector/ }));
    const save = screen.getByRole("button", { name: "Guardar" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true); // falta elegir cuál
    fireEvent.click(screen.getByRole("checkbox", { name: "Norte" }));
    fireEvent.click(save);

    expect(await screen.findByText("Salida de Sur")).toBeTruthy();
    expect(update.mock.calls[0][1].relay_ids).toEqual([1]);
    expect(dialog().queryByText(/collector\.exe/)).toBeNull(); // Norte no está activo
    // Si se cierra, se vuelve a abrir desde la lista
    fireEvent.click(dialog().getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "ver comando" }));
    fireEvent.click(await dialog().findByRole("button", { name: "Activar" }));
    expect(screen.getByText("Usar Norte como relay")).toBeTruthy();

    // Al activarse aparece el comando, sin volver a empezar
    list = [
      collector({ relay_address: "10.20.0.5:8007" }),
      { ...list[1], relays: [{ id: 1, name: "Norte", reference: "ab@10.20.0.5:8007", in_use: false }] },
    ];
    await refresh();
    await waitFor(() =>
      expect(screen.getByText('.\\collector.exe salida "ab@10.20.0.5:8007"')).toBeTruthy());
  });
});
