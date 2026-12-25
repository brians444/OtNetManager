"use client";

import { useEffect, useState } from "react";
import { Building2 } from "lucide-react";
import { authService } from "@/lib/services";
import { storeSession } from "@/lib/session";
import { CurrentUser, Tenant } from "@/types";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useTranslation } from "@/i18n/i18n-provider";

/** Empresa actual; con mas de una, permite cambiar. */
export function TenantSelector({ user }: { user: CurrentUser }) {
  const { t } = useTranslation();
  const [tenants, setTenants] = useState<Tenant[]>([]);

  useEffect(() => {
    authService.getMyTenants().then(setTenants).catch(() => setTenants([]));
  }, [user.id]);

  const handleChange = async (value: string) => {
    try {
      storeSession(await authService.switchTenant(Number(value)));
      // Recarga completa: no queda en memoria ningun dato de la empresa anterior
      window.location.href = "/devices";
    } catch {
      alert(t("platform.error"));
    }
  };

  // Sin empresa actual (administrador de plataforma), una sola ya es para elegir
  if (tenants.length > (user.tenant ? 1 : 0)) {
    return (
      <Select value={user.tenant ? String(user.tenant.id) : undefined} onValueChange={handleChange}>
        <SelectTrigger className="h-9 min-w-36" aria-label={t("platform.select")}>
          <SelectValue placeholder={t("platform.select")} />
        </SelectTrigger>
        <SelectContent>
          {tenants.map((tenant) => (
            <SelectItem key={tenant.id} value={String(tenant.id)}>{tenant.name}</SelectItem>
          ))}
        </SelectContent>
      </Select>
    );
  }

  if (!user.tenant) return null;
  return (
    <span className="flex items-center gap-2 text-sm text-muted-foreground">
      <Building2 className="h-4 w-4 shrink-0" />
      <span className="truncate">{user.tenant.name}</span>
    </span>
  );
}
