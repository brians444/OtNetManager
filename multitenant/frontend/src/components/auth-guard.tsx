"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { authService } from "@/lib/services";
import { clearSession, hasStoredToken, hasUsableSession, onTenantChangedElsewhere } from "@/lib/session";

const PUBLIC_PATHS = ["/login"];
// Unica pagina disponible mientras el rol exige doble factor y no esta activo
export const TWO_FACTOR_SETUP_PATH = "/security";

// La sesion se valida contra el backend una vez por carga de pagina, no en
// cada navegacion interna.
let sessionVerified = false;
let twoFactorSetupPending = false;

/** La pagina Seguridad avisa que el doble factor quedo activo. */
export function markTwoFactorConfigured() {
  twoFactorSetupPending = false;
}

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

  useEffect(() => onTenantChangedElsewhere(() => window.location.reload()), []);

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

    const allowOrRedirect = () => {
      if (twoFactorSetupPending && pathname !== TWO_FACTOR_SETUP_PATH) {
        router.replace(TWO_FACTOR_SETUP_PATH);
        return;
      }
      setChecked(true);
    };

    if (sessionVerified) {
      allowOrRedirect();
      return;
    }

    let cancelled = false;
    authService
      .getMe()
      .then((me) => {
        sessionVerified = true;
        twoFactorSetupPending = Boolean(me?.two_factor_required && !me?.totp_enabled);
        if (!cancelled) allowOrRedirect();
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
