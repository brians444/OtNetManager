"use client";

import { useEffect, useState } from "react";
import { authService } from "@/lib/services";
import { ShieldAlert } from "lucide-react";

type CheckState = "checking" | "allowed" | "denied";

/**
 * Defensa en profundidad para paginas admin-only (/roles, /audit, /users,
 * /network-scan): hoy solo se ocultan del menu lateral, pero la pagina en
 * si renderizaba completo para cualquier usuario logueado. El backend sigue
 * siendo la barrera real (rechaza con 403 si corresponde); esto solo evita
 * que un usuario no-admin vea el shell de la pagina y dispare los fetches.
 */
export function AdminGuard({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<CheckState>("checking");

  useEffect(() => {
    authService
      .getMe()
      .then((me) => setState(me.is_admin ? "allowed" : "denied"))
      .catch(() => setState("denied"));
  }, []);

  if (state === "checking") {
    return null;
  }

  if (state === "denied") {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background">
        <div className="text-center space-y-2">
          <ShieldAlert className="h-10 w-10 mx-auto text-muted-foreground" />
          <p className="text-lg font-medium">Acceso restringido</p>
          <p className="text-sm text-muted-foreground">Esta sección requiere permisos de administrador.</p>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
