"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { authService } from "@/lib/services";
import { clearSession, hasStoredToken, hasUsableSession } from "@/lib/session";

const PUBLIC_PATHS = ["/login"];

// La sesion se valida contra el backend una vez por carga de pagina, no en
// cada navegacion interna.
let sessionVerified = false;

/**
 * Solo muestra la app con una sesion que el backend acepta. Antes bastaba con
 * que hubiera un token en localStorage: con una sesion de una instalacion
 * anterior y el backend inaccesible (p. ej. certificado HTTPS nuevo todavia no
 * aceptado), la app quedaba a la vista sin login y nunca volvia al formulario.
 */
export function AuthGuard({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    if (PUBLIC_PATHS.includes(pathname)) {
      setChecked(true);
      return;
    }

    if (!hasStoredToken() || !hasUsableSession()) {
      clearSession();
      router.replace("/login");
      return;
    }

    if (sessionVerified) {
      setChecked(true);
      return;
    }

    let cancelled = false;
    authService
      .getMe()
      .then(() => {
        sessionVerified = true;
        if (!cancelled) setChecked(true);
      })
      .catch((error) => {
        if (cancelled) return;
        // 401: el interceptor de api.ts ya intento renovar y, si no pudo,
        // limpio la sesion. Sin respuesta (backend caido, CORS, certificado):
        // el login muestra el estado del backend y como resolverlo. La sesion
        // se conserva: si el backend vuelve, el usuario solo reingresa.
        if (error?.response?.status === 401 || error?.response?.status === 403) {
          clearSession();
        }
        router.replace("/login");
      });
    return () => {
      cancelled = true;
    };
  }, [pathname, router]);

  if (!checked) {
    return null;
  }

  return <>{children}</>;
}
