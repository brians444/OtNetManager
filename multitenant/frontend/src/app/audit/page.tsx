"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { auditService } from "@/lib/services";
import { AuditLog } from "@/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { TableStyleSelector, tableStyles, useTableStyle } from "@/components/ui/table-style-selector";
import { Badge } from "@/components/ui/badge";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useTranslation } from "@/i18n/i18n-provider";
import { AdminGuard } from "@/components/admin-guard";

const ACTION_COLORS: Record<string, string> = {
  CREATE: "bg-green-500/15 text-green-700 border-green-300",
  UPDATE: "bg-blue-500/15 text-blue-700 border-blue-300",
  DELETE: "bg-red-500/15 text-red-700 border-red-300",
};

const RESOURCE_LABEL_KEYS: Record<string, string> = {
  device: "audit.resourceLabels.device",
  subnet: "audit.resourceLabels.subnet",
  user: "audit.resourceLabels.user",
  asset_type: "audit.resourceLabels.asset_type",
  network_level: "audit.resourceLabels.network_level",
  location: "audit.resourceLabels.location",
  sector: "audit.resourceLabels.sector",
  config: "audit.resourceLabels.config",
  network_scan: "audit.resourceLabels.network_scan",
  collector: "audit.resourceLabels.collector",
  port_scan: "audit.resourceLabels.port_scan",
};

export default function AuditPage() {
  return (
    <AdminGuard>
      <AuditPageContent />
    </AdminGuard>
  );
}

function AuditPageContent() {
  const { t } = useTranslation();
  const [page, setPage] = useState(0);
  const [filters, setFilters] = useState({
    username: "",
    action: "",
    resource_type: "",
    date_from: "",
    date_to: "",
  });
  const pageSize = 25;
  const { tableStyle, setTableStyle } = useTableStyle();

  const buildParams = () => {
    const params: Record<string, any> = {
      skip: page * pageSize,
      limit: pageSize,
    };
    if (filters.username) params.username = filters.username;
    if (filters.action) params.action = filters.action;
    if (filters.resource_type) params.resource_type = filters.resource_type;
    if (filters.date_from) params.date_from = filters.date_from;
    if (filters.date_to) params.date_to = filters.date_to;
    return params;
  };

  const { data: logs, isLoading } = useQuery({
    queryKey: ["audit-logs", page, filters],
    queryFn: () => auditService.getLogs(buildParams()),
  });

  const { data: countData } = useQuery({
    queryKey: ["audit-count", filters],
    queryFn: () => {
      const { username, action, resource_type, date_from, date_to } = filters;
      const params: Record<string, any> = {};
      if (username) params.username = username;
      if (action) params.action = action;
      if (resource_type) params.resource_type = resource_type;
      if (date_from) params.date_from = date_from;
      if (date_to) params.date_to = date_to;
      return auditService.getLogCount(params);
    },
  });

  const { data: actionTypes } = useQuery({
    queryKey: ["audit-actions"],
    queryFn: () => auditService.getActionTypes(),
  });

  const { data: resourceTypes } = useQuery({
    queryKey: ["audit-resources"],
    queryFn: () => auditService.getResourceTypes(),
  });

  const totalPages = countData ? Math.ceil(countData.count / pageSize) : 0;

  const clearFilters = () => {
    setFilters({ username: "", action: "", resource_type: "", date_from: "", date_to: "" });
    setPage(0);
  };

  const formatDate = (dateStr: string) => {
    return new Date(dateStr).toLocaleString("es-ES", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  };

  return (
    <div className="min-h-screen bg-background">
      <div className="container mx-auto p-6">
        <div className="flex justify-between items-center mb-6">
          <h1 className="text-3xl font-bold">{t("audit.title")}</h1>
          <div className="flex items-center gap-4">
            <TableStyleSelector value={tableStyle} onChange={setTableStyle} />
            <div className="text-sm text-muted-foreground">
              {countData && <span>{countData.count} {t("audit.totalRecords")}</span>}
            </div>
          </div>
        </div>

        <Card className="mb-6">
          <CardContent className="pt-6">
            <div className="flex justify-between items-center mb-4">
              <h3 className="text-lg font-semibold">{t("audit.filters")}</h3>
              <Button variant="outline" size="sm" onClick={clearFilters}>
                {t("common.clearFilters")}
              </Button>
            </div>
            <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-4">
              <div>
                <label className="text-sm font-medium mb-1 block">{t("audit.user")}</label>
                <Input
                  placeholder={t("audit.searchUser")}
                  value={filters.username}
                  onChange={(e) => {
                    setFilters({ ...filters, username: e.target.value });
                    setPage(0);
                  }}
                />
              </div>
              <div>
                <label className="text-sm font-medium mb-1 block">{t("audit.action")}</label>
                <Select
                  value={filters.action}
                  onValueChange={(value) => {
                    setFilters({ ...filters, action: value });
                    setPage(0);
                  }}
                >
                  <SelectTrigger>
                    <SelectValue placeholder={t("audit.allActions")} />
                  </SelectTrigger>
                  <SelectContent>
                    {actionTypes?.map((action) => (
                      <SelectItem key={action} value={action}>
                        {action}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <label className="text-sm font-medium mb-1 block">{t("audit.resource")}</label>
                <Select
                  value={filters.resource_type}
                  onValueChange={(value) => {
                    setFilters({ ...filters, resource_type: value });
                    setPage(0);
                  }}
                >
                  <SelectTrigger>
                    <SelectValue placeholder={t("audit.allResources")} />
                  </SelectTrigger>
                  <SelectContent>
                    {resourceTypes?.map((rt) => (
                      <SelectItem key={rt} value={rt}>
                        {RESOURCE_LABEL_KEYS[rt] ? t(RESOURCE_LABEL_KEYS[rt]) : rt}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <label className="text-sm font-medium mb-1 block">{t("audit.from")}</label>
                <Input
                  type="datetime-local"
                  value={filters.date_from}
                  onChange={(e) => {
                    setFilters({ ...filters, date_from: e.target.value });
                    setPage(0);
                  }}
                />
              </div>
              <div>
                <label className="text-sm font-medium mb-1 block">{t("audit.to")}</label>
                <Input
                  type="datetime-local"
                  value={filters.date_to}
                  onChange={(e) => {
                    setFilters({ ...filters, date_to: e.target.value });
                    setPage(0);
                  }}
                />
              </div>
            </div>
          </CardContent>
        </Card>

        {isLoading ? (
          <div className="flex items-center justify-center py-12">{t("common.loading")}</div>
        ) : (
          <>
            <div className="border rounded-md overflow-hidden">
              <Table className={tableStyles[tableStyle].tableClass}>
                <TableHeader>
                  <TableRow>
                    <TableHead className={tableStyles[tableStyle].cellClass}>{t("common.date")}</TableHead>
                    <TableHead className={tableStyles[tableStyle].cellClass}>{t("audit.user")}</TableHead>
                    <TableHead className={tableStyles[tableStyle].cellClass}>{t("audit.action")}</TableHead>
                    <TableHead className={tableStyles[tableStyle].cellClass}>{t("audit.resource")}</TableHead>
                    <TableHead className={tableStyles[tableStyle].cellClass}>{t("common.name")}</TableHead>
                    <TableHead className={tableStyles[tableStyle].cellClass}>{t("audit.method")}</TableHead>
                    <TableHead className={tableStyles[tableStyle].cellClass}>{t("audit.endpoint")}</TableHead>
                    <TableHead className={tableStyles[tableStyle].cellClass}>{t("audit.ip")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {logs?.map((log) => (
                    <TableRow key={log.id} className={tableStyles[tableStyle].rowClass}>
                      <TableCell className={`text-xs whitespace-nowrap ${tableStyles[tableStyle].cellClass}`}>
                        {formatDate(log.created_at)}
                      </TableCell>
                      <TableCell className={tableStyles[tableStyle].cellClass}>{log.username || "-"}</TableCell>
                      <TableCell className={tableStyles[tableStyle].cellClass}>
                        <Badge variant="outline" className={ACTION_COLORS[log.action] || ""}>
                          {log.action}
                        </Badge>
                      </TableCell>
                      <TableCell className={tableStyles[tableStyle].cellClass}>
                        {RESOURCE_LABEL_KEYS[log.resource_type] ? t(RESOURCE_LABEL_KEYS[log.resource_type]) : log.resource_type}
                      </TableCell>
                      <TableCell className={tableStyles[tableStyle].cellClass}>{log.resource_name || "-"}</TableCell>
                      <TableCell className={tableStyles[tableStyle].cellClass}>
                        <Badge variant="secondary">{log.http_method}</Badge>
                      </TableCell>
                      <TableCell className={`text-xs font-mono max-w-[200px] truncate ${tableStyles[tableStyle].cellClass}`}>
                        {log.endpoint}
                      </TableCell>
                      <TableCell className={`text-xs ${tableStyles[tableStyle].cellClass}`}>{log.ip_address || "-"}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>

            {logs?.length === 0 && (
              <div className="text-center py-12">
                <p className="text-muted-foreground">{t("audit.noRecords")}</p>
              </div>
            )}

            {totalPages > 1 && (
              <div className="flex items-center justify-between mt-4">
                <p className="text-sm text-muted-foreground">
                  {t("common.page", { current: String(page + 1), total: String(totalPages) })}
                </p>
                <div className="flex gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setPage(Math.max(0, page - 1))}
                    disabled={page === 0}
                  >
                    <ChevronLeft className="h-4 w-4" />
                    {t("common.previous")}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setPage(Math.min(totalPages - 1, page + 1))}
                    disabled={page >= totalPages - 1}
                  >
                    {t("common.next")}
                    <ChevronRight className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
