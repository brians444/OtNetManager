"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { formatDistanceToNow } from "date-fns";
import { enUS, es } from "date-fns/locale";
import { Plus } from "lucide-react";
import { AdminGuard } from "@/components/admin-guard";
import { CollectorCommand } from "@/components/command-line";
import { ExitDialog, RelayDialog, RelayReadiness, RelayState } from "@/components/relay-dialogs";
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
  throughRelay: boolean;
  relayIds: number[];
}

type SubnetRole = "main" | "backup";

const COVERAGES: CollectorCoverage[] = ["location", "location_backup", "subnets"];
const EMPTY_FORM: CollectorForm = {
  id: null, name: "", locationId: "", coverage: "location", subnets: {}, throughRelay: false, relayIds: [],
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
  // Por id: los datos salen de la lista, que se actualiza sola
  const [relayId, setRelayId] = useState<number | null>(null);
  const [exitId, setExitId] = useState<number | null>(null);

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

  const byId = (id: number | null) => collectors?.find((c) => c.id === id);
  const relaysOf = (collector?: Collector) =>
    (collectors ?? []).filter((c) => collector?.relays.some((r) => r.id === c.id));
  const relay = byId(relayId);
  const exiting = byId(exitId);

  const onError = (error: unknown) => alert(errorDetail(error, t("collectors.error")));
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["collectors"] });

  const saveMutation = useMutation({
    mutationFn: async ({ id, name, locationId, coverage, subnets: roles, throughRelay, relayIds }: CollectorForm) => {
      const data = {
        name: name.trim(),
        location_id: Number(locationId),
        coverage,
        subnets: Object.entries(roles).map(([subnetId, role]) => ({
          subnet_id: Number(subnetId),
          is_backup: role === "backup",
        })),
        relay_ids: throughRelay ? relayIds : [],
      };
      if (id === null) return collectorService.create(data);
      const before = byId(id);
      const updated = await collectorService.update(id, data);
      const routes = (c: Collector) => c.relays.map((r) => r.id).join();
      // El alta ya incluye la salida; si está hecha, hay que cambiarla en el equipo
      if (before && before.status !== "pending" && routes(before) !== routes(updated)) setExitId(id);
      return null;
    },
    onSuccess: async (created) => {
      setForm(null);
      setEnrolling(created);
      await refresh();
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

  const pauseMutation = useMutation({
    mutationFn: ({ id, ...data }: { id: number; paused?: boolean; relay_paused?: boolean }) =>
      collectorService.pause(id, data),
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

  const togglePause = ({ id, name, paused }: Collector) => {
    if (paused || confirm(t("collectors.confirmPause", { name }))) {
      pauseMutation.mutate({ id, paused: !paused });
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
                <fieldset className="space-y-3 sm:col-span-2">
                  <legend className="text-sm font-medium">{t("relay.question")}</legend>
                  {[false, true].map((through) => (
                    <label key={String(through)} className="flex items-start gap-2 text-sm">
                      <input
                        type="radio"
                        name="route"
                        className="mt-1"
                        checked={form.throughRelay === through}
                        onChange={() => setForm({ ...form, throughRelay: through })}
                      />
                      <span>
                        {t(through ? "relay.through" : "relay.direct")}
                        <span className="block text-xs text-muted-foreground">
                          {t(through ? "relay.throughHelp" : "relay.directHelp")}
                        </span>
                      </span>
                    </label>
                  ))}
                  {form.throughRelay && (
                    <div className="space-y-2 pl-6">
                      {possibleRelays.map((option) => (
                        <div key={option.id} className="flex items-center justify-between gap-3 rounded border p-2 text-sm">
                          <label className="flex items-center gap-2">
                            <input
                              type="checkbox"
                              checked={form.relayIds.includes(option.id)}
                              onChange={() => toggleRelay(option.id)}
                            />
                            {option.name}
                          </label>
                          <RelayState relay={option} onActivate={setRelayId} />
                        </div>
                      ))}
                      <p className="text-xs text-muted-foreground">{t("relay.chooseHelp")}</p>
                    </div>
                  )}
                </fieldset>
              )}
              <div className="flex gap-2 sm:col-span-2">
                <Button
                  type="submit"
                  disabled={
                    saveMutation.isPending || !form.name.trim() || !form.locationId ||
                    (form.coverage === "subnets" && Object.keys(form.subnets).length === 0) ||
                    (form.throughRelay && form.relayIds.length === 0)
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
                  {collector.paused && (
                    <Badge variant="secondary" className="ml-1">{t("collectors.paused")}</Badge>
                  )}
                  {collector.relays.length > 0 && (
                    <p className="mt-1 text-xs text-muted-foreground">
                      {t("collectors.via", {
                        names: (collector.relays.some((r) => r.in_use)
                          ? collector.relays.filter((r) => r.in_use)
                          : collector.relays
                        ).map((r) => r.name).join(", "),
                      })}
                      {collector.status !== "pending" && (
                        <button
                          type="button"
                          className="ml-1 underline"
                          onClick={() => setExitId(collector.id)}
                        >
                          {t("relay.showCommand")}
                        </button>
                      )}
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
                          {t(collector.relay_paused ? "collectors.relayPausedAt" : "collectors.relayAt", {
                            address: collector.relay_address,
                          })}
                        </p>
                      )}
                    </>
                  ) : "-"}
                </TableCell>
                <TableCell>
                  {collector.version ? `${collector.version} (${collector.platform})` : "-"}
                </TableCell>
                <TableCell>
                  <div className="flex flex-wrap justify-end gap-2">
                  {collector.status !== "pending" && (
                    <Button
                      size="sm"
                      variant={collector.paused ? "default" : "outline"}
                      disabled={pauseMutation.isPending}
                      onClick={() => togglePause(collector)}
                    >
                      {t(collector.paused ? "collectors.resume" : "collectors.pause")}
                    </Button>
                  )}
                  <Button size="sm" variant="outline" onClick={() => setRelayId(collector.id)}>
                    {t(collector.relay_address ? "relay.isRelay" : "relay.use")}
                  </Button>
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
                        throughRelay: collector.relays.length > 0,
                        relayIds: collector.relays.map((r) => r.id),
                      })
                    }
                  >
                    {t("common.edit")}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => handleDelete(collector)}>
                    {t("common.delete")}
                  </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      {enrolling && (
        <EnrollDialog
          collector={enrolling}
          current={byId(enrolling.id) ?? enrolling}
          relays={relaysOf(byId(enrolling.id) ?? enrolling)}
          onActivate={setRelayId}
          enrolled={
            enrolling.status === "pending" &&
            collectors?.some((c) => c.id === enrolling.id && c.status !== "pending") === true
          }
          onClose={() => setEnrolling(null)}
        />
      )}
      {exiting && (
        <ExitDialog
          collector={exiting}
          relays={relaysOf(exiting)}
          onActivate={setRelayId}
          onClose={() => setExitId(null)}
        />
      )}
      {relay && (
        <RelayDialog
          key={relay.id}
          collector={relay}
          clients={(collectors ?? []).filter((c) => c.relays.some((r) => r.id === relay.id))}
          pausing={pauseMutation.isPending}
          onPause={(relay_paused) => pauseMutation.mutate({ id: relay.id, relay_paused })}
          onClose={() => setRelayId(null)}
        />
      )}
    </div>
  );
}

function EnrollDialog({ collector, current, relays, enrolled, onActivate, onClose }: {
  collector: CollectorWithCode;
  current: Collector; // el mismo, actualizado: un relay puede activarse mientras tanto
  relays: Collector[];
  enrolled: boolean;
  onActivate: (id: number) => void;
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
  const references = relays.flatMap(
    (relay) => current.relays.find((r) => r.id === relay.id)?.reference ?? [],
  );
  const command = enrollCommand(server, collector.enrollment_code, networks, references);
  // Sin ninguno activo el comando saldría directo, que es lo que no puede hacer
  const ready = references.length > 0 || relays.length === 0;

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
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
        {relays.length > 0 && (
          <div className="space-y-2">
            <p className="text-sm font-medium">{t("relay.through")}</p>
            <RelayReadiness relays={relays} onActivate={onActivate} />
            <p className="text-xs text-muted-foreground">
              {t(ready ? "collectors.relayWait" : "relay.activateFirst")}
            </p>
          </div>
        )}
        {ready && networks && <CollectorCommand command={command} />}
        {enrolled && <p className="text-sm font-medium text-green-600">{t("collectors.enrolled")}</p>}
      </DialogContent>
    </Dialog>
  );
}
