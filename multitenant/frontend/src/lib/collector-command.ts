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

/** Alta e instalación como servicio, desde la 0.7. Las comillas son necesarias en PowerShell: sin ellas separa por las comas. */
export function enrollCommand(
  server: string, code: string, networks: string, relays: string[] = [],
): string {
  const via = relays.length > 0 ? ` --via "${relays.join(",")}"` : "";
  return `install ${server} --codigo ${code} --redes "${networks}"${via}`;
}

export const DEFAULT_RELAY_PORT = 8007;

/** Una IP concreta: el colector no acepta escuchar en todas (0.0.0.0). */
export function isRelayAddress(address: string): boolean {
  const match = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3}):(\d{1,5})$/.exec(address);
  if (!match) return false;
  const [a, b, c, d, port] = match.slice(1).map(Number);
  return [a, b, c, d].every((n) => n <= 255) && a + b + c + d > 0 && port >= 1 && port <= 65535;
}

/** Desde la 0.6, tanto para ser relay como para salir por uno. */
export function supportsRelay(version: string | null): boolean {
  const [major, minor] = (version ?? "0.0").split(".").map(Number);
  return major > 0 || minor >= 6;
}

export function firewallCommand(port: string): string {
  return `netsh advfirewall firewall add rule name="Colector relay" dir=in action=allow protocol=TCP localport=${port}`;
}

/** Cambia por dónde sale un colector ya dado de alta. Sin relays, directo. */
export function exitCommand(references: string[]): string {
  return `salida "${references.join(",") || "directo"}"`;
}
