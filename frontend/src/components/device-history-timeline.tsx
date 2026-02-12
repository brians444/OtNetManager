"use client";

import { useQuery } from "@tanstack/react-query";
import { deviceHistoryService } from "@/lib/services";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Plus, Edit, Trash2, History } from "lucide-react";
import { formatDistanceToNow } from "date-fns";
import { es, enUS } from "date-fns/locale";
import { useTranslation } from "@/i18n/i18n-provider";

interface DeviceHistoryTimelineProps {
  deviceId: number;
}

const ACTION_CONFIG: Record<string, { icon: typeof Plus; color: string; labelKey: string }> = {
  CREATE: { icon: Plus, color: "bg-green-500", labelKey: "history.created" },
  UPDATE: { icon: Edit, color: "bg-blue-500", labelKey: "history.updated" },
  DELETE: { icon: Trash2, color: "bg-red-500", labelKey: "history.deleted" },
};

const FIELD_LABEL_KEYS: Record<string, string> = {
  name: "history.fieldLabels.name",
  hostname: "history.fieldLabels.hostname",
  model: "history.fieldLabels.model",
  brand: "history.fieldLabels.brand",
  detail: "history.fieldLabels.detail",
  asset_type: "history.fieldLabels.asset_type",
  network_level: "history.fieldLabels.network_level",
  location_id: "history.fieldLabels.location_id",
  sector_id: "history.fieldLabels.sector_id",
  instalacion_id: "history.fieldLabels.instalacion_id",
  is_public: "history.fieldLabels.is_public",
  access_level: "history.fieldLabels.access_level",
};

export function DeviceHistoryTimeline({ deviceId }: DeviceHistoryTimelineProps) {
  const { t, locale } = useTranslation();
  const dateLocale = locale === "es" ? es : enUS;
  const { data: history, isLoading } = useQuery({
    queryKey: ["device-history", deviceId],
    queryFn: () => deviceHistoryService.getHistory(deviceId),
  });

  if (isLoading) {
    return <p className="text-muted-foreground text-sm">{t("history.loading")}</p>;
  }

  if (!history || history.length === 0) {
    return (
      <div className="text-center py-6 text-muted-foreground">
        <History className="h-8 w-8 mx-auto mb-2 opacity-50" />
        <p className="text-sm">{t("history.noHistory")}</p>
      </div>
    );
  }

  return (
    <div className="space-y-4 max-h-[500px] overflow-y-auto">
      {history.map((entry) => {
        const config = ACTION_CONFIG[entry.action] || ACTION_CONFIG.UPDATE;
        const Icon = config.icon;

        return (
          <div key={entry.id} className="flex gap-3">
            {/* Timeline dot */}
            <div className="flex flex-col items-center">
              <div className={`w-8 h-8 rounded-full ${config.color} flex items-center justify-center`}>
                <Icon className="h-4 w-4 text-white" />
              </div>
              <div className="w-px flex-1 bg-border" />
            </div>

            {/* Content */}
            <div className="flex-1 pb-4">
              <div className="flex items-center gap-2 mb-1">
                <Badge variant="outline" className="text-xs">
                  {t(config.labelKey)}
                </Badge>
                <span className="text-sm font-medium">{entry.username || t("common.system")}</span>
                <span className="text-xs text-muted-foreground">
                  {formatDistanceToNow(new Date(entry.created_at), { addSuffix: true, locale: dateLocale })}
                </span>
              </div>

              {/* Changes table for UPDATE */}
              {entry.changes.length > 0 && (
                <div className="border rounded-md mt-2">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead className="text-xs py-1">{t("history.field")}</TableHead>
                        {entry.action === "UPDATE" && <TableHead className="text-xs py-1">{t("history.oldValue")}</TableHead>}
                        <TableHead className="text-xs py-1">{entry.action === "UPDATE" ? t("history.newValue") : t("history.value")}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {entry.changes.map((change, idx) => (
                        <TableRow key={idx}>
                          <TableCell className="text-xs py-1 font-medium">
                            {FIELD_LABEL_KEYS[change.field] ? t(FIELD_LABEL_KEYS[change.field]) : change.field}
                          </TableCell>
                          {entry.action === "UPDATE" && (
                            <TableCell className="text-xs py-1 text-muted-foreground">
                              {change.old_value !== null && change.old_value !== undefined
                                ? String(change.old_value)
                                : "-"}
                            </TableCell>
                          )}
                          <TableCell className="text-xs py-1">
                            {change.new_value !== null && change.new_value !== undefined
                              ? String(change.new_value)
                              : "-"}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
