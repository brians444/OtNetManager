import { describe, expect, it } from "vitest";
import { Subnet } from "@/types";
import { collectorServer, enrollCommand, locationNetworks } from "./collector-command";

describe("comando de alta del colector", () => {
  it("usa la dirección del backend, nunca localhost", () => {
    expect(collectorServer("https://10.0.0.1:8006", "x")).toBe("10.0.0.1:8006");
    expect(collectorServer("https://red.empresa.com", "x")).toBe("red.empresa.com:443");
    expect(collectorServer("https://localhost:8006", "srv-ot")).toBe("srv-ot:8006");
  });

  it("propone las subredes de la ubicación", () => {
    const subnets = [
      { subnet: "10.0.0.0/24", location_id: 1 },
      { subnet: "10.1.0.0/24", location_id: 2 },
      { subnet: "10.2.0.0/24", location_id: 1 },
      { subnet: "10.3.0.0/24", location_id: null },
    ] as unknown as Subnet[];
    expect(locationNetworks(subnets, 1)).toBe("10.0.0.0/24,10.2.0.0/24");
    expect(locationNetworks(subnets, null)).toBe("");
  });

  it("sale por los relays, en orden", () => {
    expect(enrollCommand("srv:8006", "AAAA", "10.0.0.0/8", ["ab12@10.0.0.5:8007", "cd34@10.0.0.6:8007"])).toBe(
      'alta srv:8006 --codigo AAAA --redes "10.0.0.0/8" --via "ab12@10.0.0.5:8007,cd34@10.0.0.6:8007"',
    );
  });

  it("entrecomilla las redes", () => {
    expect(enrollCommand("srv:8006", "AAAA-BBBB", "10.0.0.0/8,192.168.0.0/16")).toBe(
      'alta srv:8006 --codigo AAAA-BBBB --redes "10.0.0.0/8,192.168.0.0/16"',
    );
  });
});
