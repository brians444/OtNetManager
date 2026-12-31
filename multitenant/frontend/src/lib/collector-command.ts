import { Subnet } from "@/types";

/** HOST:PUERTO del backend visto desde otro equipo. */
export function collectorServer(apiUrl: string, pageHost: string): string {
  const url = new URL(apiUrl);
  const isLocal = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  const port = url.port || (url.protocol === "https:" ? "443" : "80");
  return `${isLocal ? pageHost : url.hostname}:${port}`;
}

/** Subredes ya cargadas en la ubicación, para no tener que escribirlas. */
export function locationNetworks(subnets: Subnet[], locationId: number | null): string {
  return subnets
    .filter((s) => locationId !== null && s.location_id === locationId)
    .map((s) => s.subnet)
    .join(",");
}

/** Las comillas son necesarias en PowerShell: sin ellas separa por las comas. */
export function enrollCommand(
  server: string, code: string, networks: string, relays: string[] = [],
): string {
  const via = relays.length > 0 ? ` --via "${relays.join(",")}"` : "";
  return `alta ${server} --codigo ${code} --redes "${networks}"${via}`;
}
