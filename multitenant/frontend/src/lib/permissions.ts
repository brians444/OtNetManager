"use client";

import { useQuery } from "@tanstack/react-query";
import { roleService } from "@/lib/services";

/** Permisos que la API exige para escribir (ver require_permission en el backend). */
export type PermissionName =
  | "device_create"
  | "device_update"
  | "device_delete"
  | "subnet_create"
  | "subnet_update"
  | "subnet_delete"
  | "location_manage"
  | "alert_manage"
  | "network_ping"
  | "credential_view"
  | "credential_manage";

/**
 * Permisos del usuario actual para mostrar u ocultar acciones. Es solo
 * presentacion: el backend vuelve a chequear cada escritura. Mientras cargan,
 * `can` devuelve false (los botones aparecen al llegar la respuesta).
 */
export function usePermissions() {
  const { data, isSuccess } = useQuery({
    queryKey: ["me", "permissions"],
    queryFn: () => roleService.getMyPermissions(),
    staleTime: 5 * 60 * 1000,
  });

  const can = (permission: PermissionName): boolean =>
    Boolean(data && (data.is_admin || data.permissions.includes(permission)));

  return { can, loaded: isSuccess };
}
