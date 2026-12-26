"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { errorDetail } from "@/lib/errors";
import { monitoringService } from "@/lib/services";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Activity, RefreshCw, Settings, CheckCircle, XCircle, HelpCircle, Clock, Wifi } from "lucide-react";
import { format, formatDistanceToNow } from "date-fns";
import { es } from "date-fns/locale";
import { InterfaceStatus, MonitoringConfigUpdate } from "@/types";
import { useWebSocket } from "@/lib/use-websocket";
import { useTranslation } from "@/i18n/i18n-provider";
import { usePermissions } from "@/lib/permissions";

export default function MonitoringPage() {
  useWebSocket(["monitoring"]);
  const { t } = useTranslation();

  const queryClient = useQueryClient();
  const { can } = usePermissions();
  const [configDialogOpen, setConfigDialogOpen] = useState(false);
  const [historyDialogOpen, setHistoryDialogOpen] = useState(false);
  const [selectedInterface, setSelectedInterface] = useState<InterfaceStatus | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("all");

  const { data: monitoringStatus, isLoading } = useQuery({
    queryKey: ["monitoring", "status"],
    queryFn: monitoringService.getStatus,
    refetchInterval: 30000,
    staleTime: 15000,
    retry: 1,
  });

  const { data: config } = useQuery({
    queryKey: ["monitoring", "config"],
    queryFn: monitoringService.getConfig,
    staleTime: 60000,
    retry: 1,
  });

  const { data: interfaceHistory, isLoading: historyLoading } = useQuery({
    queryKey: ["monitoring", "history", selectedInterface?.interface_id],
    queryFn: () => monitoringService.getInterfaceHistory(selectedInterface!.interface_id, 24),
    enabled: !!selectedInterface && historyDialogOpen,
  });

  const pingMutation = useMutation({
    mutationFn: (interfaceId: number) => monitoringService.pingInterface(interfaceId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["monitoring"] });
    },
    onError: (error) => alert(errorDetail(error, t("common.error"))),
  });

  const updateConfigMutation = useMutation({
    mutationFn: (data: MonitoringConfigUpdate) => monitoringService.updateConfig(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["monitoring", "config"] });
      setConfigDialogOpen(false);
    },
  });

  const getStatusIcon = (status: string) => {
    switch (status) {
      case "online":
        return <CheckCircle className="h-5 w-5 text-green-500" />;
      case "offline":
        return <XCircle className="h-5 w-5 text-red-500" />;
      default:
        return <HelpCircle className="h-5 w-5 text-gray-500" />;
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case "online":
        return <Badge className="bg-green-500">{t("monitoring.online")}</Badge>;
      case "offline":
        return <Badge variant="destructive">{t("monitoring.offline")}</Badge>;
      default:
        return <Badge variant="secondary">{t("monitoring.unknown")}</Badge>;
    }
  };

  const filteredInterfaces = monitoringStatus?.interfaces.filter((iface) => {
    if (statusFilter === "all") return true;
    return iface.status === statusFilter;
  }) || [];

  const handleConfigSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const formData = new FormData(e.currentTarget);
    updateConfigMutation.mutate({
      enabled: formData.get("enabled") === "on",
      ping_interval_seconds: parseInt(formData.get("ping_interval") as string) || 300,
      ping_timeout_seconds: parseInt(formData.get("ping_timeout") as string) || 5,
      ping_count: parseInt(formData.get("ping_count") as string) || 3,
      history_retention_days: parseInt(formData.get("retention_days") as string) || 30,
    });
  };

  if (isLoading) {
    return (
      <div className="container mx-auto py-6 px-4">
        <div className="flex items-center justify-center h-64">
          <div className="text-muted-foreground">{t("common.loading")}</div>
        </div>
      </div>
    );
  }

  return (
    <div className="container mx-auto py-6 px-4">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-3xl font-bold">{t("monitoring.title")}</h1>
          <p className="text-muted-foreground">{t("monitoring.subtitle")}</p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" onClick={() => queryClient.invalidateQueries({ queryKey: ["monitoring"] })}>
            <RefreshCw className="h-4 w-4 mr-2" />
            {t("monitoring.refresh")}
          </Button>
          <Button variant="outline" onClick={() => setConfigDialogOpen(true)}>
            <Settings className="h-4 w-4 mr-2" />
            {t("monitoring.configuration")}
          </Button>
        </div>
      </div>

      {/* Status Summary */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">
        <Card className="cursor-pointer hover:border-primary" onClick={() => setStatusFilter("all")}>
          <CardContent className="pt-4">
            <div className="flex items-center gap-3">
              <Activity className="h-8 w-8 text-blue-500" />
              <div>
                <p className="text-sm text-muted-foreground">{t("monitoring.totalInterfaces")}</p>
                <p className="text-2xl font-bold">{monitoringStatus?.total_interfaces || 0}</p>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="cursor-pointer hover:border-primary border-l-4 border-l-green-500" onClick={() => setStatusFilter("online")}>
          <CardContent className="pt-4">
            <div className="flex items-center gap-3">
              <CheckCircle className="h-8 w-8 text-green-500" />
              <div>
                <p className="text-sm text-muted-foreground">{t("monitoring.online")}</p>
                <p className="text-2xl font-bold">{monitoringStatus?.online || 0}</p>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="cursor-pointer hover:border-primary border-l-4 border-l-red-500" onClick={() => setStatusFilter("offline")}>
          <CardContent className="pt-4">
            <div className="flex items-center gap-3">
              <XCircle className="h-8 w-8 text-red-500" />
              <div>
                <p className="text-sm text-muted-foreground">{t("monitoring.offline")}</p>
                <p className="text-2xl font-bold">{monitoringStatus?.offline || 0}</p>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="cursor-pointer hover:border-primary border-l-4 border-l-gray-500" onClick={() => setStatusFilter("unknown")}>
          <CardContent className="pt-4">
            <div className="flex items-center gap-3">
              <HelpCircle className="h-8 w-8 text-gray-500" />
              <div>
                <p className="text-sm text-muted-foreground">{t("monitoring.unknown")}</p>
                <p className="text-2xl font-bold">{monitoringStatus?.unknown || 0}</p>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Filter Indicator */}
      {statusFilter !== "all" && (
        <div className="mb-4 flex items-center gap-2">
          <span className="text-sm text-muted-foreground">Filtrando por:</span>
          {getStatusBadge(statusFilter)}
          <Button variant="ghost" size="sm" onClick={() => setStatusFilter("all")}>
            Limpiar filtro
          </Button>
        </div>
      )}

      {/* Interfaces Table */}
      <Card>
        <CardHeader>
          <CardTitle>Interfaces de Red</CardTitle>
          <CardDescription>
            {filteredInterfaces.length} interfaces {statusFilter !== "all" ? `(${statusFilter})` : ""}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Estado</TableHead>
                <TableHead>Dispositivo</TableHead>
                <TableHead>Interfaz</TableHead>
                <TableHead>IP</TableHead>
                <TableHead>Latencia</TableHead>
                <TableHead>Último Check</TableHead>
                <TableHead>{t("monitoring.measuredBy")}</TableHead>
                <TableHead>Acciones</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filteredInterfaces.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={8} className="text-center text-muted-foreground py-8">
                    No hay interfaces para mostrar
                  </TableCell>
                </TableRow>
              ) : (
                filteredInterfaces.map((iface) => (
                  <TableRow key={iface.interface_id}>
                    <TableCell>{getStatusIcon(iface.status)}</TableCell>
                    <TableCell className="font-medium">{iface.device_name}</TableCell>
                    <TableCell>{iface.interface_name}</TableCell>
                    <TableCell className="font-mono">{iface.ip_address}</TableCell>
                    <TableCell>
                      {iface.latency_ms !== null ? (
                        <span className={iface.latency_ms > 100 ? "text-yellow-500" : "text-green-500"}>
                          {iface.latency_ms.toFixed(1)} ms
                        </span>
                      ) : (
                        <span className="text-muted-foreground">-</span>
                      )}
                    </TableCell>
                    <TableCell>
                      {iface.last_check ? (
                        <span className="text-sm text-muted-foreground">
                          {formatDistanceToNow(new Date(iface.last_check), { addSuffix: true, locale: es })}
                        </span>
                      ) : (
                        <span className="text-muted-foreground">Nunca</span>
                      )}
                    </TableCell>
                    <TableCell className="text-sm text-muted-foreground">
                      {iface.measured_by ?? (iface.last_check ? t("monitoring.server") : "-")}
                    </TableCell>
                    <TableCell>
                      <div className="flex items-center gap-2">
                        {can("network_ping") && (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => pingMutation.mutate(iface.interface_id)}
                          disabled={pingMutation.isPending}
                        >
                          <Wifi className="h-4 w-4" />
                        </Button>
                        )}
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => {
                            setSelectedInterface(iface);
                            setHistoryDialogOpen(true);
                          }}
                        >
                          <Clock className="h-4 w-4" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {/* Config Dialog */}
      <Dialog open={configDialogOpen} onOpenChange={setConfigDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Configuración de Monitoreo</DialogTitle>
            <DialogDescription>Ajusta los parámetros del monitoreo automático</DialogDescription>
          </DialogHeader>
          <form onSubmit={handleConfigSubmit}>
            <div className="space-y-4 py-4">
              <div className="flex items-center justify-between">
                <Label htmlFor="enabled">Monitoreo Habilitado</Label>
                <Switch id="enabled" name="enabled" defaultChecked={config?.enabled} />
              </div>
              <div className="space-y-2">
                <Label htmlFor="ping_interval">Intervalo de Ping (segundos)</Label>
                <Input
                  id="ping_interval"
                  name="ping_interval"
                  type="number"
                  defaultValue={config?.ping_interval_seconds || 300}
                  min={60}
                  max={3600}
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="ping_timeout">Timeout de Ping (segundos)</Label>
                <Input
                  id="ping_timeout"
                  name="ping_timeout"
                  type="number"
                  defaultValue={config?.ping_timeout_seconds || 5}
                  min={1}
                  max={30}
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="ping_count">Número de Pings</Label>
                <Input
                  id="ping_count"
                  name="ping_count"
                  type="number"
                  defaultValue={config?.ping_count || 3}
                  min={1}
                  max={10}
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="retention_days">Retención de Historial (días)</Label>
                <Input
                  id="retention_days"
                  name="retention_days"
                  type="number"
                  defaultValue={config?.history_retention_days || 30}
                  min={1}
                  max={365}
                />
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setConfigDialogOpen(false)}>
                Cancelar
              </Button>
              <Button type="submit" disabled={updateConfigMutation.isPending}>
                Guardar
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* History Dialog */}
      <Dialog open={historyDialogOpen} onOpenChange={setHistoryDialogOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>Historial de Estado</DialogTitle>
            <DialogDescription>
              {selectedInterface?.device_name} - {selectedInterface?.interface_name} ({selectedInterface?.ip_address})
            </DialogDescription>
          </DialogHeader>
          <div className="py-4">
            {historyLoading ? (
              <div className="text-center text-muted-foreground py-8">Cargando historial...</div>
            ) : interfaceHistory ? (
              <div className="space-y-4">
                <div className="flex items-center justify-between p-3 bg-muted rounded">
                  <span>Uptime (últimas 24h)</span>
                  <span className="text-xl font-bold">
                    {interfaceHistory.uptime_percentage.toFixed(1)}%
                  </span>
                </div>
                <div className="max-h-[300px] overflow-y-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Estado</TableHead>
                        <TableHead>Latencia</TableHead>
                        <TableHead>Fecha/Hora</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {interfaceHistory.history.length === 0 ? (
                        <TableRow>
                          <TableCell colSpan={3} className="text-center text-muted-foreground">
                            No hay historial disponible
                          </TableCell>
                        </TableRow>
                      ) : (
                        interfaceHistory.history.map((entry) => (
                          <TableRow key={entry.id}>
                            <TableCell>{getStatusBadge(entry.status)}</TableCell>
                            <TableCell>
                              {entry.latency_ms !== null ? `${entry.latency_ms.toFixed(1)} ms` : "-"}
                            </TableCell>
                            <TableCell>
                              {format(new Date(entry.checked_at), "dd/MM/yyyy HH:mm:ss")}
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                    </TableBody>
                  </Table>
                </div>
              </div>
            ) : null}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
