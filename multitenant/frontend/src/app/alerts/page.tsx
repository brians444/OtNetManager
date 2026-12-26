"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { alertService } from "@/lib/services";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { AlertTriangle, Bell, CheckCircle, Eye, Settings, Plus, Trash2 } from "lucide-react";
import { format, formatDistanceToNow } from "date-fns";
import { es } from "date-fns/locale";
import { AlertResponse, AlertConfigCreate, AlertConfigUpdate } from "@/types";
import { useWebSocket } from "@/lib/use-websocket";
import { useTranslation } from "@/i18n/i18n-provider";
import { usePermissions } from "@/lib/permissions";

export default function AlertsPage() {
  useWebSocket(["alerts"]);
  const { t } = useTranslation();

  const queryClient = useQueryClient();
  const { can } = usePermissions();
  const [statusFilter, setStatusFilter] = useState<string>("active");
  const [severityFilter, setSeverityFilter] = useState<string>("all");
  const [selectedAlert, setSelectedAlert] = useState<AlertResponse | null>(null);
  const [configDialogOpen, setConfigDialogOpen] = useState(false);
  const [editingConfig, setEditingConfig] = useState<{ id: number; name: string; enabled: boolean; offline_threshold: number; severity: string } | null>(null);

  const { data: alerts, isLoading } = useQuery({
    queryKey: ["alerts", statusFilter, severityFilter],
    queryFn: () => alertService.getAlerts({
      status: statusFilter !== "all" ? statusFilter : undefined,
      severity: severityFilter !== "all" ? severityFilter : undefined,
    }),
    staleTime: 30000,
    retry: 1,
  });

  const { data: alertConfigs } = useQuery({
    queryKey: ["alert-configs"],
    queryFn: alertService.getAlertConfigs,
    staleTime: 60000,
    retry: 1,
  });

  const acknowledgeMutation = useMutation({
    mutationFn: (id: number) => alertService.acknowledgeAlert(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["alerts"] });
      setSelectedAlert(null);
    },
  });

  const resolveMutation = useMutation({
    mutationFn: (id: number) => alertService.resolveAlert(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["alerts"] });
      setSelectedAlert(null);
    },
  });

  const createConfigMutation = useMutation({
    mutationFn: (data: AlertConfigCreate) => alertService.createAlertConfig(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["alert-configs"] });
      setConfigDialogOpen(false);
      setEditingConfig(null);
    },
  });

  const updateConfigMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: AlertConfigUpdate }) => alertService.updateAlertConfig(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["alert-configs"] });
      setConfigDialogOpen(false);
      setEditingConfig(null);
    },
  });

  const deleteConfigMutation = useMutation({
    mutationFn: (id: number) => alertService.deleteAlertConfig(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["alert-configs"] });
    },
  });

  const getSeverityBadge = (severity: string) => {
    switch (severity) {
      case "critical":
        return <Badge variant="destructive">{t("alerts.critical")}</Badge>;
      case "warning":
        return <Badge className="bg-yellow-500">{t("alerts.warning")}</Badge>;
      default:
        return <Badge variant="secondary">{t("alerts.info")}</Badge>;
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case "active":
        return <Badge variant="destructive">{t("alerts.active")}</Badge>;
      case "acknowledged":
        return <Badge className="bg-blue-500">{t("alerts.acknowledged")}</Badge>;
      case "resolved":
        return <Badge variant="secondary">{t("alerts.resolved")}</Badge>;
      default:
        return <Badge variant="outline">{status}</Badge>;
    }
  };

  const handleConfigSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const formData = new FormData(e.currentTarget);
    const data = {
      name: formData.get("name") as string,
      enabled: formData.get("enabled") === "on",
      offline_threshold: parseInt(formData.get("offline_threshold") as string) || 3,
      severity: formData.get("severity") as string,
    };

    if (editingConfig?.id) {
      updateConfigMutation.mutate({ id: editingConfig.id, data });
    } else {
      createConfigMutation.mutate(data);
    }
  };

  const activeAlertsCount = alerts?.filter((a) => a.status === "active").length || 0;
  const acknowledgedAlertsCount = alerts?.filter((a) => a.status === "acknowledged").length || 0;

  return (
    <div className="container mx-auto py-6 px-4">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-3xl font-bold">{t("alerts.title")}</h1>
          <p className="text-muted-foreground">{t("monitoring.subtitle")}</p>
        </div>
      </div>

      <Tabs defaultValue="alerts" className="space-y-4">
        <TabsList>
          <TabsTrigger value="alerts" className="flex items-center gap-2">
            <Bell className="h-4 w-4" />
            Alertas
            {activeAlertsCount > 0 && (
              <Badge variant="destructive" className="ml-1">{activeAlertsCount}</Badge>
            )}
          </TabsTrigger>
          <TabsTrigger value="config" className="flex items-center gap-2">
            <Settings className="h-4 w-4" />
            Configuración
          </TabsTrigger>
        </TabsList>

        <TabsContent value="alerts">
          {/* Filters */}
          <Card className="mb-4">
            <CardContent className="pt-4">
              <div className="flex flex-wrap items-center gap-4">
                <div className="flex items-center gap-2">
                  <Label>Estado:</Label>
                  <Select value={statusFilter} onValueChange={setStatusFilter}>
                    <SelectTrigger className="w-[150px]">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="all">Todos</SelectItem>
                      <SelectItem value="active">Activas</SelectItem>
                      <SelectItem value="acknowledged">Reconocidas</SelectItem>
                      <SelectItem value="resolved">Resueltas</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="flex items-center gap-2">
                  <Label>Severidad:</Label>
                  <Select value={severityFilter} onValueChange={setSeverityFilter}>
                    <SelectTrigger className="w-[150px]">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="all">Todas</SelectItem>
                      <SelectItem value="critical">Crítico</SelectItem>
                      <SelectItem value="warning">Advertencia</SelectItem>
                      <SelectItem value="info">Info</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Alerts Table */}
          <Card>
            <CardHeader>
              <CardTitle>Lista de Alertas</CardTitle>
              <CardDescription>
                {alerts?.length || 0} alertas encontradas
              </CardDescription>
            </CardHeader>
            <CardContent>
              {isLoading ? (
                <div className="text-center text-muted-foreground py-8">Cargando alertas...</div>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Severidad</TableHead>
                      <TableHead>Estado</TableHead>
                      <TableHead>Título</TableHead>
                      <TableHead>Dispositivo</TableHead>
                      <TableHead>IP</TableHead>
                      <TableHead>Creada</TableHead>
                      <TableHead>Acciones</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {!alerts || alerts.length === 0 ? (
                      <TableRow>
                        <TableCell colSpan={7} className="text-center text-muted-foreground py-8">
                          No hay alertas para mostrar
                        </TableCell>
                      </TableRow>
                    ) : (
                      alerts.map((alert) => (
                        <TableRow key={alert.id}>
                          <TableCell>{getSeverityBadge(alert.severity)}</TableCell>
                          <TableCell>{getStatusBadge(alert.status)}</TableCell>
                          <TableCell className="font-medium max-w-[200px] truncate">{alert.title}</TableCell>
                          <TableCell>{alert.device_name}</TableCell>
                          <TableCell className="font-mono">{alert.ip_address}</TableCell>
                          <TableCell>
                            <span className="text-sm text-muted-foreground">
                              {formatDistanceToNow(new Date(alert.created_at), { addSuffix: true, locale: es })}
                            </span>
                          </TableCell>
                          <TableCell>
                            <div className="flex items-center gap-2">
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => setSelectedAlert(alert)}
                              >
                                <Eye className="h-4 w-4" />
                              </Button>
                              {can("alert_manage") && alert.status === "active" && (
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() => acknowledgeMutation.mutate(alert.id)}
                                  disabled={acknowledgeMutation.isPending}
                                >
                                  <CheckCircle className="h-4 w-4" />
                                </Button>
                              )}
                              {can("alert_manage") && alert.status !== "resolved" && (
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() => resolveMutation.mutate(alert.id)}
                                  disabled={resolveMutation.isPending}
                                >
                                  <AlertTriangle className="h-4 w-4" />
                                </Button>
                              )}
                            </div>
                          </TableCell>
                        </TableRow>
                      ))
                    )}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="config">
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle>Configuraciones de Alertas</CardTitle>
                  <CardDescription>Define reglas para la generación de alertas</CardDescription>
                </div>
                <Button onClick={() => { setEditingConfig(null); setConfigDialogOpen(true); }}>
                  <Plus className="h-4 w-4 mr-2" />
                  Nueva Configuración
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Nombre</TableHead>
                    <TableHead>Dispositivo/Interfaz</TableHead>
                    <TableHead>Estado</TableHead>
                    <TableHead>Umbral Offline</TableHead>
                    <TableHead>Severidad</TableHead>
                    <TableHead>Acciones</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {!alertConfigs || alertConfigs.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={6} className="text-center text-muted-foreground py-8">
                        No hay configuraciones de alertas
                      </TableCell>
                    </TableRow>
                  ) : (
                    alertConfigs.map((config) => (
                      <TableRow key={config.id}>
                        <TableCell className="font-medium">{config.name}</TableCell>
                        <TableCell>
                          {config.device_name ? (
                            <span>{config.device_name} - {config.interface_name}</span>
                          ) : (
                            <Badge variant="outline">Global</Badge>
                          )}
                        </TableCell>
                        <TableCell>
                          <Badge variant={config.enabled ? "default" : "secondary"}>
                            {config.enabled ? "Activo" : "Inactivo"}
                          </Badge>
                        </TableCell>
                        <TableCell>{config.offline_threshold} checks</TableCell>
                        <TableCell>{getSeverityBadge(config.severity)}</TableCell>
                        <TableCell>
                          <div className="flex items-center gap-2">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => {
                                setEditingConfig({
                                  id: config.id,
                                  name: config.name,
                                  enabled: config.enabled,
                                  offline_threshold: config.offline_threshold,
                                  severity: config.severity,
                                });
                                setConfigDialogOpen(true);
                              }}
                            >
                              <Settings className="h-4 w-4" />
                            </Button>
                            {config.id !== 1 && (
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => deleteConfigMutation.mutate(config.id)}
                                disabled={deleteConfigMutation.isPending}
                              >
                                <Trash2 className="h-4 w-4" />
                              </Button>
                            )}
                          </div>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>

      {/* Alert Detail Dialog */}
      <Dialog open={!!selectedAlert} onOpenChange={() => setSelectedAlert(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Detalle de Alerta</DialogTitle>
          </DialogHeader>
          {selectedAlert && (
            <div className="space-y-4">
              <div className="flex items-center gap-2">
                {getSeverityBadge(selectedAlert.severity)}
                {getStatusBadge(selectedAlert.status)}
              </div>
              <div>
                <Label className="text-muted-foreground">Título</Label>
                <p className="font-medium">{selectedAlert.title}</p>
              </div>
              <div>
                <Label className="text-muted-foreground">Mensaje</Label>
                <p>{selectedAlert.message || "Sin mensaje adicional"}</p>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <Label className="text-muted-foreground">
                    {selectedAlert.collector_id ? t("audit.resourceLabels.collector") : "Dispositivo"}
                  </Label>
                  <p>{selectedAlert.device_name}</p>
                </div>
                {!selectedAlert.collector_id && (
                  <>
                    <div>
                      <Label className="text-muted-foreground">Interfaz</Label>
                      <p>{selectedAlert.interface_name}</p>
                    </div>
                    <div>
                      <Label className="text-muted-foreground">IP</Label>
                      <p className="font-mono">{selectedAlert.ip_address}</p>
                    </div>
                  </>
                )}
                <div>
                  <Label className="text-muted-foreground">Creada</Label>
                  <p>{format(new Date(selectedAlert.created_at), "dd/MM/yyyy HH:mm:ss")}</p>
                </div>
              </div>
              {selectedAlert.acknowledged_at && (
                <div>
                  <Label className="text-muted-foreground">Reconocida</Label>
                  <p>
                    {format(new Date(selectedAlert.acknowledged_at), "dd/MM/yyyy HH:mm:ss")} por {selectedAlert.acknowledged_by_name}
                  </p>
                </div>
              )}
              {selectedAlert.resolved_at && (
                <div>
                  <Label className="text-muted-foreground">Resuelta</Label>
                  <p>
                    {format(new Date(selectedAlert.resolved_at), "dd/MM/yyyy HH:mm:ss")} por {selectedAlert.resolved_by_name}
                  </p>
                </div>
              )}
            </div>
          )}
          <DialogFooter>
            {can("alert_manage") && selectedAlert?.status === "active" && (
              <Button
                variant="outline"
                onClick={() => acknowledgeMutation.mutate(selectedAlert.id)}
                disabled={acknowledgeMutation.isPending}
              >
                <CheckCircle className="h-4 w-4 mr-2" />
                Reconocer
              </Button>
            )}
            {can("alert_manage") && selectedAlert?.status !== "resolved" && (
              <Button
                onClick={() => resolveMutation.mutate(selectedAlert!.id)}
                disabled={resolveMutation.isPending}
              >
                <AlertTriangle className="h-4 w-4 mr-2" />
                Resolver
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Config Dialog */}
      <Dialog open={configDialogOpen} onOpenChange={setConfigDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editingConfig?.id ? "Editar" : "Nueva"} Configuración de Alerta</DialogTitle>
            <DialogDescription>Define las condiciones para generar alertas</DialogDescription>
          </DialogHeader>
          <form onSubmit={handleConfigSubmit}>
            <div className="space-y-4 py-4">
              <div className="space-y-2">
                <Label htmlFor="name">Nombre</Label>
                <Input
                  id="name"
                  name="name"
                  defaultValue={editingConfig?.name || ""}
                  required
                />
              </div>
              <div className="flex items-center justify-between">
                <Label htmlFor="enabled">Habilitado</Label>
                <Switch id="enabled" name="enabled" defaultChecked={editingConfig?.enabled ?? true} />
              </div>
              <div className="space-y-2">
                <Label htmlFor="offline_threshold">Umbral de Offline (checks consecutivos)</Label>
                <Input
                  id="offline_threshold"
                  name="offline_threshold"
                  type="number"
                  defaultValue={editingConfig?.offline_threshold || 3}
                  min={1}
                  max={10}
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="severity">Severidad</Label>
                <Select name="severity" defaultValue={editingConfig?.severity || "warning"}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="info">Info</SelectItem>
                    <SelectItem value="warning">Advertencia</SelectItem>
                    <SelectItem value="critical">Crítico</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setConfigDialogOpen(false)}>
                Cancelar
              </Button>
              <Button type="submit" disabled={createConfigMutation.isPending || updateConfigMutation.isPending}>
                Guardar
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
