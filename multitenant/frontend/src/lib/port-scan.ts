/** Puertos TCP que se prueban por defecto, con su uso habitual. Es solo una
 * referencia: un equipo puede usar el puerto para otra cosa. */
export const COMMON_PORTS: Record<number, string> = {
  21: "FTP",
  22: "SSH",
  23: "Telnet",
  25: "SMTP",
  53: "DNS",
  80: "HTTP",
  102: "Siemens S7",
  135: "RPC (Windows)",
  139: "NetBIOS",
  443: "HTTPS",
  445: "SMB",
  502: "Modbus TCP",
  1433: "SQL Server",
  1883: "MQTT",
  2404: "IEC 60870-5-104",
  3306: "MySQL",
  3389: "RDP",
  4840: "OPC UA",
  5432: "PostgreSQL",
  5900: "VNC",
  8080: "HTTP alt.",
  8443: "HTTPS alt.",
  9600: "Omron FINS",
  20000: "DNP3",
  44818: "EtherNet/IP",
};

export const MAX_SCAN_PORTS = 1024;

/** Puertos por pedido: con 4 a la vez y 3 s de espera, el avance se actualiza
 * como mucho cada 24 s. El servidor acepta hasta 64. */
export const SCAN_BATCH = 32;

/** "80,443,8000-8100" en orden y sin repetir, o null si no es válido. */
export function parsePorts(text: string): number[] | null {
  const ports = new Set<number>();
  for (const part of text.split(",").map((p) => p.trim()).filter(Boolean)) {
    const match = /^(\d{1,5})(?:\s*-\s*(\d{1,5}))?$/.exec(part);
    if (!match) return null;
    const from = Number(match[1]);
    const to = Number(match[2] ?? match[1]);
    if (from < 1 || to > 65535 || from > to) return null;
    for (let port = from; port <= to; port++) ports.add(port);
  }
  if (ports.size === 0 || ports.size > MAX_SCAN_PORTS) return null;
  return [...ports].sort((a, b) => a - b);
}
