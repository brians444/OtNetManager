"use client";

import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { AlertTriangle, Loader2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useTranslation } from "@/i18n/i18n-provider";
import { errorDetail } from "@/lib/errors";
import { COMMON_PORTS, MAX_SCAN_PORTS, SCAN_BATCH, parsePorts } from "@/lib/port-scan";
import { deviceService } from "@/lib/services";
import { Device, PortScanEntry, PortState } from "@/types";

const STATE_STYLES: Record<PortState, string> = {
  open: "bg-green-500/15 text-green-700 border-green-300",
  closed: "bg-muted text-muted-foreground",
  filtered: "bg-amber-500/15 text-amber-700 border-amber-300",
};

interface Scan {
  ip: string;
  collector: string | null;
  total: number;
  done: number;
  results: PortScanEntry[];
  error: string | null;
}

export function PortScanDialog({ device, onClose }: { device: Device; onClose: () => void }) {
  const { t } = useTranslation();
  const interfaces = device.interfaces.filter((i) => i.ip_address);
  const [interfaceId, setInterfaceId] = useState(
    (interfaces.find((i) => i.is_primary) ?? interfaces[0]).id,
  );
  const [mode, setMode] = useState<"common" | "custom">("common");
  const [customPorts, setCustomPorts] = useState("");
  const [showAll, setShowAll] = useState(false);
  const [scan, setScan] = useState<Scan | null>(null);
  const [stopping, setStopping] = useState(false);
  const stop = useRef(false);

  const ports = mode === "common" ? Object.keys(COMMON_PORTS).map(Number) : parsePorts(customPorts);

  const mutation = useMutation({
    // De a tandas, para mostrar el avance y poder detenerlo
    mutationFn: async (wanted: number[]) => {
      stop.current = false;
      setStopping(false);
      const ip = interfaces.find((i) => i.id === interfaceId)?.ip_address ?? "";
      let current: Scan = {
        ip, collector: null, total: wanted.length, done: 0, results: [], error: null,
      };
      setScan(current);
      while (current.done < wanted.length && !stop.current) {
        const batch = wanted.slice(current.done, current.done + SCAN_BATCH);
        const answer = await deviceService.scanPorts(device.id, interfaceId, batch);
        current = {
          ...current,
          collector: answer.collector_name,
          done: current.done + batch.length,
          results: [...current.results, ...answer.results],
          error: answer.error ?? current.error,
        };
        setScan(current);
      }
    },
  });

  // Al cerrar, no pedir más tandas
  useEffect(() => () => {
    stop.current = true;
  }, []);

  const count = (state: PortState) => scan?.results.filter((r) => r.state === state).length ?? 0;
  const visible = scan?.results.filter((r) => showAll || r.state === "open") ?? [];
  const finished = scan !== null && !mutation.isPending;

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{t("portScan.title")}</DialogTitle>
          <DialogDescription>{device.name}</DialogDescription>
        </DialogHeader>

        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (ports) mutation.mutate(ports);
          }}
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="text-sm font-medium mb-1 block">{t("portScan.interface")}</label>
              <Select
                value={String(interfaceId)}
                onValueChange={(value) => setInterfaceId(Number(value))}
                disabled={mutation.isPending}
              >
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  {interfaces.map((i) => (
                    <SelectItem key={i.id} value={String(i.id)}>{i.ip_address} ({i.name})</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <label className="text-sm font-medium mb-1 block">{t("portScan.ports")}</label>
              <Select
                value={mode}
                onValueChange={(value) => setMode(value as "common" | "custom")}
                disabled={mutation.isPending}
              >
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="common">
                    {t("portScan.common", { count: Object.keys(COMMON_PORTS).length })}
                  </SelectItem>
                  <SelectItem value="custom">{t("portScan.custom")}</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>

          {mode === "custom" && (
            <div>
              <Input
                value={customPorts}
                onChange={(e) => setCustomPorts(e.target.value)}
                disabled={mutation.isPending}
                aria-label={t("portScan.ports")}
                placeholder="80,443,8000-8100"
              />
              <p className={`text-xs mt-1 ${customPorts && !ports ? "text-destructive" : "text-muted-foreground"}`}>
                {t(customPorts && !ports ? "portScan.invalid" : "portScan.customHint", { max: MAX_SCAN_PORTS })}
              </p>
            </div>
          )}

          <p className="flex gap-2 rounded-md border border-amber-300 bg-amber-500/10 p-3 text-sm">
            <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0 text-amber-600" />
            {t("portScan.warning")}
          </p>

          {mutation.isPending ? (
            <div className="flex items-center gap-3">
              <Button
                type="button"
                variant="outline"
                disabled={stopping}
                onClick={() => {
                  stop.current = true;
                  setStopping(true);
                }}
              >
                {t(stopping ? "portScan.stopping" : "portScan.stop")}
              </Button>
              <Loader2 className="h-4 w-4 animate-spin" />
              <span className="text-sm text-muted-foreground">
                {t("portScan.progress", { done: scan?.done ?? 0, total: scan?.total ?? 0 })}
              </span>
            </div>
          ) : (
            <Button type="submit" disabled={!ports}>{t("portScan.start")}</Button>
          )}
        </form>

        {mutation.isError && (
          <p role="alert" className="text-sm text-destructive">
            {errorDetail(mutation.error, t("portScan.failed"))}
          </p>
        )}

        {scan && scan.done > 0 && (
          <div className="space-y-3">
            <p className="text-sm text-muted-foreground">
              <span className="font-mono">{scan.ip}</span>
              {" · "}{t("portScan.scannedBy", { name: scan.collector ?? "" })}
            </p>
            {finished && scan.done < scan.total && (
              <p className="text-sm">{t("portScan.stopped", { done: scan.done, total: scan.total })}</p>
            )}
            {scan.error && (
              <p className="text-sm text-destructive">{t("portScan.partial", { error: scan.error })}</p>
            )}
            <div className="flex flex-wrap items-center gap-2">
              {(["open", "closed", "filtered"] as const).map((state) => (
                <Badge key={state} variant="outline" className={STATE_STYLES[state]}>
                  {t(`portScan.${state}`)}: {count(state)}
                </Badge>
              ))}
              <label className="ml-auto flex items-center gap-2 text-sm">
                <Checkbox checked={showAll} onCheckedChange={(value) => setShowAll(value === true)} />
                {t("portScan.showAll")}
              </label>
            </div>
            {visible.length > 0 && (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t("portScan.port")}</TableHead>
                    <TableHead>{t("portScan.usualService")}</TableHead>
                    <TableHead>{t("portScan.state")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {visible.map((r) => (
                    <TableRow key={r.port}>
                      <TableCell className="font-mono">{r.port}</TableCell>
                      <TableCell>{COMMON_PORTS[r.port] ?? "-"}</TableCell>
                      <TableCell>
                        <Badge variant="outline" className={STATE_STYLES[r.state]}>
                          {t(`portScan.${r.state}`)}
                        </Badge>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
            {finished && count("open") === 0 && (
              <p className="text-sm text-muted-foreground">
                {t(count("closed") === 0 ? "portScan.noAnswer" : "portScan.noOpen")}
              </p>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
