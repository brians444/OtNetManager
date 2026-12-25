/**
 * Sesion guardada en localStorage. Los tokens se leen sin verificar la firma
 * (eso lo hace el backend): solo sirve para descartar sesiones vencidas o
 * basura sin depender de que el backend responda.
 */
const ACCESS_KEY = "access_token";
const REFRESH_KEY = "refresh_token";

function readClaim(token: string | null, claim: "exp" | "tenant"): number | null {
  if (!token) return null;
  try {
    const payload = token.split(".")[1];
    const json = atob(payload.replace(/-/g, "+").replace(/_/g, "/"));
    const value = JSON.parse(json)[claim];
    return typeof value === "number" ? value : null;
  } catch {
    return null;
  }
}

function isAlive(token: string | null): boolean {
  const exp = readClaim(token, "exp");
  return exp !== null && exp * 1000 > Date.now();
}

/** Hay una sesion que todavia se puede usar: access vigente, o refresh
 * vigente para renovarlo. */
export function hasUsableSession(): boolean {
  return isAlive(localStorage.getItem(ACCESS_KEY)) || isAlive(localStorage.getItem(REFRESH_KEY));
}

export function hasStoredToken(): boolean {
  return !!localStorage.getItem(ACCESS_KEY);
}

export function clearSession(): void {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

export function storeSession(tokens: { access_token: string; refresh_token: string }): void {
  localStorage.setItem(ACCESS_KEY, tokens.access_token);
  localStorage.setItem(REFRESH_KEY, tokens.refresh_token);
}

/**
 * Avisa cuando otra pestaña cambia de tenant o de usuario. La sesion se
 * comparte entre pestañas: sin recargar, esta seguiria mostrando los datos de
 * una empresa mientras guarda los cambios en otra.
 */
export function onTenantChangedElsewhere(callback: () => void): () => void {
  const handler = (event: StorageEvent) => {
    if (event.key !== ACCESS_KEY || !event.newValue) return;
    if (readClaim(event.oldValue, "tenant") !== readClaim(event.newValue, "tenant")) callback();
  };
  window.addEventListener("storage", handler);
  return () => window.removeEventListener("storage", handler);
}
