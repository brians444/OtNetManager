import { describe, expect, it } from "vitest";
import { parsePorts } from "./port-scan";

describe("lista de puertos a escanear", () => {
  it("acepta puertos y rangos, ordenados y sin repetir", () => {
    expect(parsePorts("443, 80, 8000-8002,80,")).toEqual([80, 443, 8000, 8001, 8002]);
    expect(parsePorts("1-1024")).toHaveLength(1024);
  });

  it.each(["", ",", "0", "65536", "90-80", "80;443", "http", "-1", "1-1025"])(
    "rechaza %j",
    (text) => expect(parsePorts(text)).toBeNull(),
  );
});
