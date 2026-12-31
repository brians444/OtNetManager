import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { deviceService } from "@/lib/services";
import { I18nProvider } from "@/i18n/i18n-provider";
import { Device } from "@/types";
import { PortScanDialog } from "./port-scan-dialog";

const device = {
  id: 1,
  name: "PLC",
  interfaces: [
    { id: 7, name: "eth0", ip_address: null, is_primary: false },
    { id: 8, name: "eth1", ip_address: "10.0.0.5", is_primary: true },
  ],
} as unknown as Device;

const open = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <I18nProvider><PortScanDialog device={device} onClose={() => {}} /></I18nProvider>
    </QueryClientProvider>,
  );

describe("escaneo de puertos", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    Element.prototype.scrollIntoView = () => {}; // jsdom no lo tiene y Radix lo usa
  });

  it("muestra los abiertos y quién escaneó", async () => {
    const scanPorts = vi.spyOn(deviceService, "scanPorts").mockImplementation(
      async (id, _interface, ports) => ({
        device_id: id, ip_address: "10.0.0.5", collector_name: "Norte", error: null,
        results: ports.map((port) => ({ port, state: port === 502 ? "open" : "closed" })),
      }),
    );
    open();
    fireEvent.click(screen.getByRole("button", { name: "Escanear" }));
    expect(await screen.findByText("Modbus TCP")).toBeTruthy();
    expect(screen.getByText(/colector Norte/)).toBeTruthy();
    expect(screen.queryByText("Siemens S7")).toBeNull(); // cerrado
    expect(scanPorts.mock.calls[0].slice(0, 2)).toEqual([1, 8]);
  });

  it("al detenerlo termina la tanda en curso y no pide otra", async () => {
    let finish = () => {};
    const scanPorts = vi.spyOn(deviceService, "scanPorts").mockImplementation(
      () => new Promise((resolve) => {
        finish = () => resolve({
          device_id: 1, ip_address: "10.0.0.5", collector_name: "Norte", error: null,
          results: [{ port: 1, state: "closed" }],
        });
      }),
    );
    open();
    fireEvent.keyDown(screen.getAllByRole("combobox")[1], { key: "ArrowDown" });
    fireEvent.keyDown(await screen.findByRole("option", { name: "Elegir puertos" }), { key: "Enter" });
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "1-100" } });
    fireEvent.click(screen.getByRole("button", { name: "Escanear" }));
    fireEvent.click(await screen.findByRole("button", { name: "Detener" }));
    await waitFor(() => expect(scanPorts).toHaveBeenCalledTimes(1));
    finish();
    expect(await screen.findByText("Escaneo detenido: 32 de 100 puertos")).toBeTruthy();
    expect(scanPorts).toHaveBeenCalledTimes(1);
  });
});
