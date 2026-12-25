"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { formatDistanceToNow } from "date-fns";
import { enUS, es } from "date-fns/locale";
import { Copy, Plus } from "lucide-react";
import { AdminGuard } from "@/components/admin-guard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Combobox } from "@/components/ui/combobox";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useTranslation } from "@/i18n/i18n-provider";
import { collectorServer, enrollCommand, locationNetworks } from "@/lib/collector-command";
import { getApiUrl } from "@/lib/config";
import { errorDetail } from "@/lib/errors";
import { collectorService, locationService, subnetService } from "@/lib/services";
import { Collector, CollectorWithCode } from "@/types";

const STATUS_VARIANT = {
  connected: "default",
  disconnected: "destructive",
  pending: "secondary",
} as const;

interface CollectorForm {
  id: number | null; // null: nuevo
  name: string;
  locationId: string;
}

export default function CollectorsPage() {
  return (
    <AdminGuard>
      <Collectors />
    </AdminGuard>
  );
}

function Collectors() {
  const { t, locale } = useTranslation();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<CollectorForm | null>(null);
  const [enrolling, setEnrolling] = useState<CollectorWithCode | null>(null);

  const { data: collectors } = useQuery({
    queryKey: ["collectors"],
    queryFn: () => collectorService.list(),
    refetchInterval: 10_000,
  });
  const { data: locations } = useQuery({
    queryKey: ["locations"],
    queryFn: () => locationService.getLocations(),
  });

  const onError = (error: unknown) => alert(errorDetail(error, t("collectors.error")));
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["collectors"] });

  const saveMutation = useMutation({
    mutationFn: async ({ id, name, locationId }: CollectorForm) => {
      const data = { name: name.trim(), location_id: Number(locationId) };
      if (id === null) return collectorService.create(data);
      await collectorService.update(id, data);
      return null;
    },
    onSuccess: (created) => {
      setForm(null);
      setEnrolling(created);
      refresh();
    },
    onError,
  });
  const codeMutation = useMutation({
    mutationFn: (id: number) => collectorService.renewCode(id),
    onSuccess: setEnrolling,
    onError,
  });
  const deleteMutation = useMutation({
    mutationFn: (id: number) => collectorService.delete(id),
    onSuccess: refresh,
    onError,
  });

  const handleDelete = (collector: Collector) => {
    if (confirm(t("collectors.confirmDelete").replace("{name}", collector.name))) {
      deleteMutation.mutate(collector.id);
    }
  };

  const lastSeen = (collector: Collector) =>
    collector.last_seen_at
      ? formatDistanceToNow(new Date(collector.last_seen_at), {
          addSuffix: true,
          locale: locale === "es" ? es : enUS,
        })
      : "-";

  return (
    <div className="container mx-auto p-6 space-y-6">
      <div className="flex justify-between items-center gap-4">
        <div>
          <h1 className="text-3xl font-bold">{t("collectors.title")}</h1>
          <p className="text-muted-foreground">{t("collectors.subtitle")}</p>
        </div>
        <Button onClick={() => setForm({ id: null, name: "", locationId: "" })}>
          <Plus className="mr-2 h-4 w-4" /> {t("collectors.add")}
        </Button>
      </div>

      {form && (
        <Card>
          <CardContent className="pt-6">
            <form
              className="grid gap-4 sm:grid-cols-2"
              onSubmit={(e) => {
                e.preventDefault();
                saveMutation.mutate(form);
              }}
            >
              <div className="space-y-1">
                <Label htmlFor="name">{t("collectors.name")}</Label>
                <Input
                  id="name"
                  required
                  maxLength={100}
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label>{t("collectors.location")}</Label>
                <Combobox
                  options={(locations ?? []).map((l) => ({ value: String(l.id), label: l.name }))}
                  value={form.locationId}
                  onValueChange={(locationId) => setForm({ ...form, locationId })}
                />
              </div>
              <div className="flex gap-2 sm:col-span-2">
                <Button type="submit" disabled={saveMutation.isPending || !form.name.trim() || !form.locationId}>
                  {t("collectors.save")}
                </Button>
                <Button type="button" variant="outline" onClick={() => setForm(null)}>
                  {t("collectors.cancel")}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <div className="border rounded-md overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("collectors.name")}</TableHead>
              <TableHead>{t("collectors.location")}</TableHead>
              <TableHead>{t("common.status")}</TableHead>
              <TableHead>{t("collectors.lastSeen")}</TableHead>
              <TableHead>{t("collectors.version")}</TableHead>
              <TableHead className="text-right">{t("common.actions")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {collectors?.length === 0 && (
              <TableRow>
                <TableCell colSpan={6} className="text-center text-muted-foreground">
                  {t("collectors.empty")}
                </TableCell>
              </TableRow>
            )}
            {collectors?.map((collector) => (
              <TableRow key={collector.id}>
                <TableCell className="font-medium">
                  {collector.name}
                  {collector.denied_count > 0 && (
                    <p className="text-xs font-normal text-destructive">
                      {t("collectors.denied").replace("{count}", String(collector.denied_count))}
                    </p>
                  )}
                  {collector.last_error && (
                    <p className="text-xs font-normal text-destructive">{collector.last_error}</p>
                  )}
                </TableCell>
                <TableCell>{collector.location_name ?? t("collectors.noLocation")}</TableCell>
                <TableCell>
                  <Badge variant={STATUS_VARIANT[collector.status]}>
                    {t(`collectors.${collector.status}`)}
                  </Badge>
                </TableCell>
                <TableCell>{lastSeen(collector)}</TableCell>
                <TableCell>
                  {collector.version ? `${collector.version} (${collector.platform})` : "-"}
                </TableCell>
                <TableCell className="text-right space-x-2 whitespace-nowrap">
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={codeMutation.isPending}
                    onClick={() => codeMutation.mutate(collector.id)}
                  >
                    {t("collectors.newCode")}
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      setForm({
                        id: collector.id,
                        name: collector.name,
                        locationId: String(collector.location_id ?? ""),
                      })
                    }
                  >
                    {t("common.edit")}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => handleDelete(collector)}>
                    {t("common.delete")}
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      {enrolling && (
        <EnrollDialog
          collector={enrolling}
          enrolled={
            enrolling.status === "pending" &&
            collectors?.some((c) => c.id === enrolling.id && c.status !== "pending") === true
          }
          onClose={() => setEnrolling(null)}
        />
      )}
    </div>
  );
}

function EnrollDialog({ collector, enrolled, onClose }: {
  collector: CollectorWithCode;
  enrolled: boolean;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [edited, setEdited] = useState<string | null>(null);
  const { data: subnets } = useQuery({
    queryKey: ["subnets"],
    queryFn: () => subnetService.getSubnets(),
  });
  const networks = edited ?? locationNetworks(subnets ?? [], collector.location_id);
  const server = collectorServer(getApiUrl(), window.location.hostname);
  const command = enrollCommand(server, collector.enrollment_code, networks);

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>{t("collectors.enrollTitle").replace("{name}", collector.name)}</DialogTitle>
          <DialogDescription>{t("collectors.enrollHelp")}</DialogDescription>
        </DialogHeader>
        <div className="space-y-1">
          <Label htmlFor="networks">{t("collectors.networks")}</Label>
          <Input
            id="networks"
            placeholder="10.20.0.0/16,192.168.1.0/24"
            value={networks}
            onChange={(e) => setEdited(e.target.value.replace(/["\s]/g, ""))}
          />
          <p className="text-xs text-muted-foreground">{t("collectors.networksHelp")}</p>
        </div>
        {networks && (
          <>
            <CommandLine label="Windows" command={`.\\collector.exe ${command}`} />
            <CommandLine label="Linux" command={`sudo ./collector-linux ${command}`} />
          </>
        )}
        {enrolled && <p className="text-sm font-medium text-green-600">{t("collectors.enrolled")}</p>}
      </DialogContent>
    </Dialog>
  );
}

function CommandLine({ label, command }: { label: string; command: string }) {
  const { t } = useTranslation();
  // El portapapeles solo existe con HTTPS y el front instalado usa HTTP: ahí
  // el texto se selecciona entero con un clic.
  const canCopy = window.isSecureContext;
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between">
        <Label>{label}</Label>
        {canCopy && (
          <Button size="sm" variant="ghost" onClick={() => navigator.clipboard.writeText(command)}>
            <Copy className="mr-2 h-3 w-3" /> {t("collectors.copy")}
          </Button>
        )}
      </div>
      <code className="block select-all break-all rounded bg-muted p-3 text-sm">{command}</code>
    </div>
  );
}
