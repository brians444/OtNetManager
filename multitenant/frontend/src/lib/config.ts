const PLACEHOLDER = "BACKEND_URL_PLACEHOLDER";
const DEFAULT_API_URL = "http://localhost:8000";

declare global {
  interface Window {
    __RUNTIME_CONFIG__?: { apiUrl?: string };
  }
}

function isUsable(url: string | undefined): url is string {
  return !!url && !url.includes(PLACEHOLDER);
}

/**
 * URL del backend. Prioriza /runtime-config.js (servido sin cache) sobre el
 * valor embebido en el build: los chunks de /_next/static se cachean como
 * "immutable", asi que una URL parcheada dentro de ellos puede quedar vieja
 * en navegadores que ya visitaron una instalacion anterior.
 */
export function getApiUrl(): string {
  if (typeof window !== "undefined") {
    const runtimeUrl = window.__RUNTIME_CONFIG__?.apiUrl;
    if (isUsable(runtimeUrl)) return runtimeUrl.replace(/\/$/, "");
  }
  const buildUrl = process.env.NEXT_PUBLIC_API_URL;
  if (isUsable(buildUrl)) return buildUrl.replace(/\/$/, "");
  return DEFAULT_API_URL;
}
