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
import { Collector, CollectorCoverage, CollectorWithCode } from "@/types";

const STATUS_VARIANT = {
  connected: "default",
  disconnected: "destructive",
  no_route: "destructive",
  pending: "secondary",
} as const;

interface CollectorForm {
  id: number | null; // null: nuevo
  name: string;
  locationId: string;
  coverage: CollectorCoverage;
  subnets: Record<number, SubnetRole>;
  relayIds: number[];
}

type SubnetRole = "main" | "backup";

const COVERAGES: CollectorCoverage[] = ["location", "location_backup", "subnets"];
const EMPTY_FORM: CollectorForm = {
  id: null, name: "", locationId: "", coverage: "location", subnets: {}, relayIds: [],
};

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

  const { data: subnets } = useQuery({
    queryKey: ["subnets"],
    queryFn: () => subnetService.getSubnets(),
  });
  const locationSubnets = (subnets ?? []).filter(
    (s) => form?.locationId && s.location_id === Number(form.locationId),
  );

  const onError = (error: unknown) => alert(errorDetail(error, t("collectors.error")));
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["collectors"] });

  const saveMutation = useMutation({
    mutationFn: async ({ id, name, locationId, coverage, subnets: roles, relayIds }: CollectorForm) => {
      const data = {
        name: name.trim(),
        location_id: Number(locationId),
        coverage,
        subnets: Object.entries(roles).map(([subnetId, role]) => ({
          subnet_id: Number(subnetId),
          is_backup: role === "backup",
        })),
        relay_ids: relayIds,
      };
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

  const setSubnetRole = (subnetId: number, role: SubnetRole | "") => {
    if (!form) return;
    const roles = { ...form.subnets };
    if (role) roles[subnetId] = role;
    else delete roles[subnetId];
    setForm({ ...form, subnets: roles });
  };

  const toggleRelay = (relayId: number) => {
    if (!form) return;
    const relayIds = form.relayIds.includes(relayId)
      ? form.relayIds.filter((id) => id !== relayId)
      : [...form.relayIds, relayId];
    setForm({ ...form, relayIds });
  };
  const possibleRelays = (collectors ?? []).filter((c) => c.id !== form?.id);

  const coverageText = (collector: Collector) =>
    collector.coverage === "subnets"
      ? collector.subnets
          .map((s) => (s.is_backup ? `${s.name} (${t("collectors.backup")})` : s.name))
          .join(", ") || t("collectors.noSubnets")
      : t(`collectors.coverage_${collector.coverage}`);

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
        <Button onClick={() => setForm(EMPTY_FORM)}>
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
                  onValueChange={(locationId) => setForm({ ...form, locationId, subnets: {} })}
                />
              </div>
              <div className="space-y-1 sm:col-span-2">
                <Label htmlFor="coverage">{t("collectors.measures")}</Label>
                <select
                  id="coverage"
                  className="h-10 w-full rounded-md border bg-background px-3 text-sm"
                  value={form.coverage}
                  onChange={(e) =>
                    setForm({ ...form, coverage: e.target.value as CollectorCoverage, subnets: {} })
                  }
                >
                  {COVERAGES.map((c) => (
                    <option key={c} value={c}>{t(`collectors.coverage_${c}`)}</option>
                  ))}
                </select>
                <p className="text-xs text-muted-foreground">{t(`collectors.help_${form.coverage}`)}</p>
              </div>
              {form.coverage === "subnets" && (
                <div className="space-y-2 sm:col-span-2">
                  {locationSubnets.length === 0 && (
                    <p className="text-sm text-muted-foreground">{t("collectors.locationWithoutSubnets")}</p>
                  )}
                  {locationSubnets.map((subnet) => (
                    <label key={subnet.id} className="flex items-center justify-between gap-4 text-sm">
                      <span>{subnet.name} <span className="font-mono text-muted-foreground">{subnet.subnet}</span></span>
                      <select
                        className="h-9 rounded-md border bg-background px-2 text-sm"
                        value={form.subnets[subnet.id] ?? ""}
                        onChange={(e) => setSubnetRole(subnet.id, e.target.value as SubnetRole | "")}
                      >
                        <option value="">{t("collectors.notMeasured")}</option>
                        <option value="main">{t("collectors.main")}</option>
                        <option value="backup">{t("collectors.backup")}</option>
                      </select>
                    </label>
                  ))}
                </div>
              )}
              {possibleRelays.length > 0 && (
                <fieldset className="space-y-2 sm:col-span-2">
                  <legend className="text-sm font-medium">{t("collectors.relays")}</legend>
                  <p className="text-xs text-muted-foreground">{t("collectors.relaysHelp")}</p>
                  {possibleRelays.map((relay) => (
                    <label key={relay.id} className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={form.relayIds.includes(relay.id)}
                        onChange={() => toggleRelay(relay.id)}
                      />
                      {relay.name}
                      <span className="font-mono text-xs text-muted-foreground">
                        {relay.relay_address ?? t("collectors.relayOff")}
                      </span>
                    </label>
                  ))}
                  {form.id !== null && form.relayIds.length > 0 && (
                    <p className="text-xs text-muted-foreground">{t("collectors.relaysEnrolled")}</p>
                  )}
                </fieldset>
              )}
              <div className="flex gap-2 sm:col-span-2">
                <Button
                  type="submit"
                  disabled={
                    saveMutation.isPending || !form.name.trim() || !form.locationId ||
                    (form.coverage === "subnets" && Object.keys(form.subnets).length === 0)
                  }
                >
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
              <TableHead>{t("collectors.measures")}</TableHead>
              <TableHead>{t("common.status")}</TableHead>
              <TableHead>{t("collectors.lastSeen")}</TableHead>
              <TableHead>{t("collectors.host")}</TableHead>
              <TableHead>{t("collectors.version")}</TableHead>
              <TableHead className="text-right">{t("common.actions")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {collectors?.length === 0 && (
              <TableRow>
                <TableCell colSpan={8} className="text-center text-muted-foreground">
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
                  {coverageText(collector)}
                  <p className="text-xs text-muted-foreground">
                    {t("collectors.targets").replace("{count}", String(collector.target_count))}
                  </p>
                </TableCell>
                <TableCell>
                  <Badge variant={STATUS_VARIANT[collector.status]}>
                    {t(`collectors.${collector.status}`)}
                  </Badge>
                  {collector.relays.length > 0 && (
                    <p className="mt-1 text-xs text-muted-foreground">
                      {t("collectors.via", {
                        names: (collector.relays.some((r) => r.in_use)
                          ? collector.relays.filter((r) => r.in_use)
                          : collector.relays
                        ).map((r) => r.name).join(", "),
                      })}
                    </p>
                  )}
                </TableCell>
                <TableCell>{lastSeen(collector)}</TableCell>
                <TableCell>
                  {collector.hostname ? (
                    <>
                      {collector.hostname}
                      <p className="text-xs text-muted-foreground">{collector.os}</p>
                      <p className="text-xs font-mono text-muted-foreground">
                        {collector.ip_addresses.join(", ")}
                      </p>
                      {collector.relay_address && (
                        <p className="text-xs text-muted-foreground">
                          {t("collectors.relayAt", { address: collector.relay_address })}
                        </p>
                      )}
                    </>
                  ) : "-"}
                </TableCell>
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
                        coverage: collector.coverage,
                        subnets: Object.fromEntries(
                          collector.subnets.map((s) => [s.subnet_id, s.is_backup ? "backup" : "main"]),
                        ),
                        relayIds: collector.relays.map((r) => r.id),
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
  const assigned = collector.subnets.map((s) => s.cidr).join(",");
  const networks = edited ?? (assigned || locationNetworks(subnets ?? [], collector.location_id));
  const server = collectorServer(getApiUrl(), window.location.hostname);
  const relays = collector.relays.flatMap((r) => r.reference ?? []);
  const relaysOff = collector.relays.filter((r) => r.reference === null);
  const command = enrollCommand(server, collector.enrollment_code, networks, relays);
  // Sin ninguno activo el comando saldría directo, que es lo que no puede hacer
  const ready = networks && (relays.length > 0 || relaysOff.length === 0);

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
        {relaysOff.length > 0 && (
          <p role="alert" className="text-sm text-destructive">
            {t("collectors.relaysInactive", { names: relaysOff.map((r) => r.name).join(", ") })}
          </p>
        )}
        {relays.length > 0 && (
          <p className="text-xs text-muted-foreground">{t("collectors.relayWait")}</p>
        )}
        {ready && (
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
