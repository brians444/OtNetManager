"use client";

import { useState } from "react";
import { isAxiosError } from "axios";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { authService, platformService } from "@/lib/services";
import { TenantDetail } from "@/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useTranslation } from "@/i18n/i18n-provider";

const EMPTY_FORM = { name: "", username: "", email: "", password: "" };

export default function PlatformPage() {
  const { t } = useTranslation();
  const { data: me } = useQuery({ queryKey: ["me"], queryFn: () => authService.getMe() });

  if (!me) return null;
  if (!me.is_platform_admin) {
    return <p className="container mx-auto p-6 text-muted-foreground">{t("platform.denied")}</p>;
  }
  return <Tenants />;
}

function Tenants() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<typeof EMPTY_FORM | null>(null);

  const { data: tenants } = useQuery({
    queryKey: ["platform-tenants"],
    queryFn: () => platformService.getTenants(),
  });

  const onError = (error: unknown) => {
    const detail = isAxiosError(error) ? error.response?.data?.detail : null;
    alert(typeof detail === "string" ? detail : t("platform.error"));
  };
  const onSuccess = () => {
    setForm(null);
    queryClient.invalidateQueries({ queryKey: ["platform-tenants"] });
  };

  const createMutation = useMutation({
    mutationFn: ({ name, ...admin }: typeof EMPTY_FORM) => platformService.createTenant({ name, admin }),
    onSuccess,
    onError,
  });
  const updateMutation = useMutation({
    mutationFn: ({ id, ...data }: { id: number; name?: string; is_active?: boolean }) =>
      platformService.updateTenant(id, data),
    onSuccess,
    onError,
  });

  const withTenant = (key: string, tenant: TenantDetail) => t(key).replace("{tenant}", tenant.name);

  const handleRename = (tenant: TenantDetail) => {
    const name = prompt(t("platform.name"), tenant.name)?.trim();
    if (name && name !== tenant.name) updateMutation.mutate({ id: tenant.id, name });
  };

  const handleToggle = (tenant: TenantDetail) => {
    if (tenant.is_active && !confirm(withTenant("platform.confirmDeactivate", tenant))) return;
    updateMutation.mutate({ id: tenant.id, is_active: !tenant.is_active });
  };

  const handleAddMember = async (tenant: TenantDetail) => {
    const username = prompt(withTenant("platform.addMemberPrompt", tenant))?.trim();
    if (!username) return;
    try {
      await platformService.addMember(tenant.id, {
        username,
        is_admin: confirm(withTenant("platform.memberIsAdmin", tenant)),
      });
      alert(withTenant("platform.memberAdded", tenant).replace("{user}", username));
    } catch (error) {
      onError(error);
    }
  };

  const field = (key: keyof typeof EMPTY_FORM, label: string, type = "text") => (
    <div className="space-y-1">
      <Label htmlFor={key}>{t(label)}</Label>
      <Input
        id={key}
        type={type}
        required
        minLength={key === "password" ? 8 : undefined}
        autoComplete={key === "password" ? "new-password" : "off"}
        value={form?.[key] ?? ""}
        onChange={(e) => form && setForm({ ...form, [key]: e.target.value })}
      />
    </div>
  );

  return (
    <div className="container mx-auto p-6 space-y-6">
      <div className="flex justify-between items-center">
        <div>
          <h1 className="text-3xl font-bold">{t("platform.title")}</h1>
          <p className="text-muted-foreground">{t("platform.subtitle")}</p>
        </div>
        <Button onClick={() => setForm(EMPTY_FORM)}>
          <Plus className="mr-2 h-4 w-4" /> {t("platform.add")}
        </Button>
      </div>

      {form && (
        <Card>
          <CardContent className="pt-6">
            <form
              className="grid gap-4 sm:grid-cols-2"
              onSubmit={(e) => {
                e.preventDefault();
                createMutation.mutate(form);
              }}
            >
              {field("name", "platform.name")}
              {field("username", "platform.adminUser")}
              {field("email", "platform.email", "email")}
              {field("password", "platform.password", "password")}
              <div className="flex gap-2 sm:col-span-2">
                <Button type="submit" disabled={createMutation.isPending}>{t("platform.create")}</Button>
                <Button type="button" variant="outline" onClick={() => setForm(null)}>
                  {t("platform.cancel")}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <div className="border rounded-md overflow-hidden">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("platform.name")}</TableHead>
              <TableHead>{t("common.status")}</TableHead>
              <TableHead className="text-right">{t("common.actions")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {tenants?.map((tenant) => (
              <TableRow key={tenant.id}>
                <TableCell className="font-medium">{tenant.name}</TableCell>
                <TableCell>
                  <Badge variant={tenant.is_active ? "default" : "secondary"}>
                    {t(tenant.is_active ? "platform.active" : "platform.inactive")}
                  </Badge>
                </TableCell>
                <TableCell className="text-right space-x-2">
                  <Button size="sm" variant="outline" onClick={() => handleAddMember(tenant)}>
                    {t("platform.addMember")}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => handleRename(tenant)}>
                    {t("platform.rename")}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => handleToggle(tenant)}>
                    {t(tenant.is_active ? "platform.deactivate" : "platform.activate")}
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
