"use client";

import { ReactNode, useState } from "react";
import { CheckCircle2, Loader2, PauseCircle } from "lucide-react";
import { CollectorCommand, CommandLine } from "@/components/command-line";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useTranslation } from "@/i18n/i18n-provider";
import { DEFAULT_RELAY_PORT, exitCommand, firewallCommand, isRelayAddress, supportsRelay } from "@/lib/collector-command";
import { Collector } from "@/types";

function Step({ number, title, children }: { number: number; title: string; children?: ReactNode }) {
  return (
    <li className="flex gap-3">
      <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary text-xs font-medium text-primary-foreground">
        {number}
      </span>
      <div className="min-w-0 flex-1 space-y-2">
        <p className="text-sm font-medium">{title}</p>
        {children}
      </div>
    </li>
  );
}

/** Cómo hacer que otros colectores salgan por este. `collector` se actualiza solo:
 * el último paso cambia cuando el equipo se reconecta como relay. */
export function RelayDialog({ collector, clients, pausing, onPause, onClose }: {
  collector: Collector;
  clients: Collector[]; // los que ya eligieron salir por este
  pausing: boolean;
  onPause: (paused: boolean) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [ip, setIp] = useState(collector.ip_addresses[0] ?? "");
  const [port, setPort] = useState(String(DEFAULT_RELAY_PORT));
  const address = `${ip.trim()}:${port}`;
  const names = clients.map((c) => c.name).join(", ");

  let content: ReactNode;
  if (collector.status === "pending") {
    content = <p className="text-sm">{t("relay.pending")}</p>;
  } else if (!supportsRelay(collector.version)) {
    content = <p className="text-sm">{t("relay.oldVersion", { version: collector.version ?? "?" })}</p>;
  } else if (collector.relay_address) {
    content = (
      <div className="space-y-4">
        {collector.relay_paused ? (
          <p className="flex items-center gap-2 text-sm font-medium">
            <PauseCircle className="h-4 w-4" /> {t("relay.paused")}
          </p>
        ) : (
          <p className="flex items-center gap-2 text-sm font-medium text-green-600">
            <CheckCircle2 className="h-4 w-4" /> {t("relay.active", { address: collector.relay_address })}
          </p>
        )}
        <p className="text-sm">{names ? t("relay.usedBy", { names }) : t("relay.next")}</p>
        <div className="space-y-1">
          <Button
            size="sm"
            variant={collector.relay_paused ? "default" : "outline"}
            disabled={pausing}
            onClick={() => onPause(!collector.relay_paused)}
          >
            {t(collector.relay_paused ? "relay.resume" : "relay.pause")}
          </Button>
          <p className="text-xs text-muted-foreground">
            {t(collector.relay_paused ? "relay.resumeHelp" : "relay.pauseHelp", { name: collector.name })}
          </p>
        </div>
        <details className="text-sm">
          <summary className="cursor-pointer text-muted-foreground">{t("relay.disable")}</summary>
          <div className="mt-2 space-y-2">
            <CollectorCommand command="relay no" platform={collector.platform} />
            <p className="text-xs text-muted-foreground">{t("relay.restart")}</p>
          </div>
        </details>
      </div>
    );
  } else {
    content = (
      <ol className="space-y-5">
        <Step number={1} title={t("relay.stepAddress", { name: collector.name })}>
          <div className="flex gap-2">
            <div className="flex-1 space-y-1">
              <Label htmlFor="relay-ip">{t("relay.ip")}</Label>
              <Input id="relay-ip" list="relay-ips" value={ip} onChange={(e) => setIp(e.target.value)} />
              <datalist id="relay-ips">
                {collector.ip_addresses.map((option) => <option key={option} value={option} />)}
              </datalist>
            </div>
            <div className="w-28 space-y-1">
              <Label htmlFor="relay-port">{t("relay.port")}</Label>
              <Input id="relay-port" inputMode="numeric" value={port} onChange={(e) => setPort(e.target.value.trim())} />
            </div>
          </div>
          <p className="text-xs text-muted-foreground">{t("relay.addressHelp")}</p>
        </Step>
        {isRelayAddress(address) ? (
          <>
            <Step number={2} title={t("relay.stepRun", { name: collector.name })}>
              <CollectorCommand command={`relay ${address}`} platform={collector.platform} />
              <p className="text-xs text-muted-foreground">{t("relay.restart")}</p>
            </Step>
            <Step number={3} title={t("relay.stepFirewall", { port })}>
              {!collector.platform?.startsWith("linux") && (
                <CommandLine label="Windows" command={firewallCommand(port)} />
              )}
              <p className="text-xs text-muted-foreground">{t("relay.firewallHelp")}</p>
            </Step>
            <Step number={4} title={t("relay.stepWait")}>
              <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin" /> {t("relay.waiting", { name: collector.name })}
              </p>
            </Step>
          </>
        ) : (
          <p role="alert" className="text-sm text-destructive">{t("relay.invalidAddress")}</p>
        )}
      </ol>
    );
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{t("relay.title", { name: collector.name })}</DialogTitle>
          <DialogDescription>{t("relay.description", { name: collector.name })}</DialogDescription>
        </DialogHeader>
        {content}
      </DialogContent>
    </Dialog>
  );
}

/** Lista de relays con su estado y, si falta, cómo activarlos. */
export function RelayReadiness({ relays, onActivate }: {
  relays: Collector[];
  onActivate: (id: number) => void;
}) {
  const { t } = useTranslation();
  return (
    <ul className="space-y-2">
      {relays.map((relay) => (
        <li key={relay.id} className="flex items-center justify-between gap-3 rounded border p-2 text-sm">
          <span>{relay.name}</span>
          <RelayState relay={relay} onActivate={onActivate} />
        </li>
      ))}
    </ul>
  );
}

export function RelayState({ relay, onActivate }: {
  relay: Collector;
  onActivate: (id: number) => void;
}) {
  const { t } = useTranslation();
  if (relay.relay_address) {
    return (
      <span className="flex items-center gap-2">
        <span className="font-mono text-xs text-muted-foreground">{relay.relay_address}</span>
        <Badge variant={relay.relay_paused ? "secondary" : "default"}>
          {t(relay.relay_paused ? "relay.pausedShort" : "relay.ready")}
        </Badge>
        {relay.relay_paused && (
          <Button type="button" size="sm" variant="outline" onClick={() => onActivate(relay.id)}>
            {t("relay.view")}
          </Button>
        )}
      </span>
    );
  }
  return (
    <span className="flex items-center gap-2">
      <Badge variant="secondary">{t("relay.notReady")}</Badge>
      <Button type="button" size="sm" variant="outline" onClick={() => onActivate(relay.id)}>
        {t("relay.activate")}
      </Button>
    </span>
  );
}

/** Qué ejecutar en un colector ya dado de alta al que se le cambió la salida. */
export function ExitDialog({ collector, relays, onActivate, onClose }: {
  collector: Collector;
  relays: Collector[];
  onActivate: (id: number) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const references = collector.relays.flatMap((r) => r.reference ?? []);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{t("relay.exitTitle", { name: collector.name })}</DialogTitle>
          <DialogDescription>{t("relay.exitDescription", { name: collector.name })}</DialogDescription>
        </DialogHeader>
        {!supportsRelay(collector.version) && (
          <p role="alert" className="text-sm text-destructive">
            {t("relay.oldVersion", { version: collector.version ?? "?" })}
          </p>
        )}
        {relays.length > 0 && <RelayReadiness relays={relays} onActivate={onActivate} />}
        {relays.length > 0 && references.length === 0 ? (
          <p className="text-sm">{t("relay.activateFirst")}</p>
        ) : (
          <>
            <CollectorCommand command={exitCommand(references)} platform={collector.platform} />
            <p className="text-xs text-muted-foreground">{t("relay.restart")}</p>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
