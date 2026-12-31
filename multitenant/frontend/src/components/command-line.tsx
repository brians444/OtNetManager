"use client";

import { Copy } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { useTranslation } from "@/i18n/i18n-provider";

/** Comando para ejecutar en otro equipo. */
export function CommandLine({ label, command }: { label: string; command: string }) {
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

/** El mismo comando del colector en los dos sistemas. Con `platform` conocida
 * (la informa el colector) muestra solo el que corresponde. */
export function CollectorCommand({ command, platform }: { command: string; platform?: string | null }) {
  return (
    <>
      {!platform?.startsWith("linux") && (
        <CommandLine label="Windows" command={`.\\collector.exe ${command}`} />
      )}
      {!platform?.startsWith("windows") && (
        <CommandLine label="Linux" command={`sudo ./collector-linux ${command}`} />
      )}
    </>
  );
}
