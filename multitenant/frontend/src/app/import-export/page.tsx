"use client";

import { useState, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "@/i18n/i18n-provider";
import { importExportService, webhookService } from "@/lib/services";
import { ImportPreview, ImportResponse, ExportResponse, WebhookConfig, WebhookConfigCreate, WebhookConfigUpdate, WebhookEvent } from "@/types";
import { buildWebhookPayload, describeBulkResult, BulkMessage } from "@/lib/webhook-form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Progress } from "@/components/ui/progress";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Upload,
  Download,
  FileText,
  Database,
  Users,
  AlertTriangle,
  CheckCircle,
  Eye,
  RefreshCw,
  FileSpreadsheet,
  Webhook,
  Plus,
  Trash2,
  Pencil,
  Send,
} from "lucide-react";

const WEBHOOK_EVENTS: { value: WebhookEvent; label: string }[] = [
  { value: "device.created", label: "Dispositivo creado" },
  { value: "device.updated", label: "Dispositivo actualizado" },
  { value: "device.deleted", label: "Dispositivo eliminado" },
];

const emptyWebhookForm: WebhookConfigCreate = {
  name: "",
  url: "",
  events: ["device.created"],
  enabled: true,
  secret: "",
};

export default function ImportExportPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [selectedEntityType, setSelectedEntityType] = useState<string>("devices");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [mergeMode, setMergeMode] = useState<boolean>(true);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [isDragging, setIsDragging] = useState(false);

  // Webhook state
  const [webhookDialog, setWebhookDialog] = useState(false);
  const [editingWebhook, setEditingWebhook] = useState<WebhookConfig | null>(null);
  const [webhookForm, setWebhookForm] = useState<WebhookConfigCreate>(emptyWebhookForm);
  const [removeSecret, setRemoveSecret] = useState(false);
  const [bulkResult, setBulkResult] = useState<BulkMessage | null>(null);

  // Mutations
  const previewMutation = useMutation({
    mutationFn: ({ entityType, file }: { entityType: string; file: File }) =>
      importExportService.previewImport(entityType, file),
    onSuccess: (data) => {
      setPreview(data);
    },
  });

  const importMutation = useMutation({
    mutationFn: ({ entityType, file, mergeMode, dryRun }: {
      entityType: string;
      file: File;
      mergeMode: boolean;
      dryRun: boolean;
    }) => importExportService.importData(entityType, file, mergeMode, dryRun),
    onSuccess: (data) => {
      if (data.preview) {
        setPreview(data.preview);
      }
      alert(data.message);
      if (!data.preview) {
        // Importación real completada
        setSelectedFile(null);
        setPreview(null);
        if (fileInputRef.current) {
          fileInputRef.current.value = "";
        }
        queryClient.invalidateQueries({ queryKey: ["devices"] });
      }
    },
  });

  const exportMutation = useMutation({
    mutationFn: ({ entityType, format, filters }: {
      entityType: string;
      format: "csv" | "json";
      filters?: Record<string, any>;
    }) => importExportService.exportData(entityType, format, filters),
    onSuccess: async (data) => {
      if (data.success && data.download_url) {
        // Descargar archivo
        const blob = await importExportService.downloadFile(data.filename!);
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = data.filename!;
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(url);
        document.body.removeChild(a);
      }
      alert(data.message);
    },
  });

  const credentialsExportMutation = useMutation({
    mutationFn: () => importExportService.exportCredentials(),
    onSuccess: (blob) => {
      // Sin regex con corchetes: Tailwind escanea este archivo y toma
      // corchetes con dos puntos adentro por clases arbitrarias de CSS
      // y genera reglas invalidas que rompen el build.
      const d = new Date();
      const pad = (n: number) => String(n).padStart(2, "0");
      const stamp =
        `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}_` +
        `${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`;
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `credenciales_${stamp}.csv`;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      document.body.removeChild(a);
    },
    onError: () => {
      alert("No se pudieron exportar las credenciales.");
    },
  });

  // Webhook queries & mutations
  const { data: webhooks = [], isLoading: webhooksLoading } = useQuery({
    queryKey: ["webhooks"],
    queryFn: () => webhookService.list(),
  });

  const createWebhookMutation = useMutation({
    mutationFn: (data: WebhookConfigCreate) => webhookService.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["webhooks"] });
      setWebhookDialog(false);
      setWebhookForm(emptyWebhookForm);
      setEditingWebhook(null);
    },
  });

  const updateWebhookMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: WebhookConfigUpdate }) =>
      webhookService.update(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["webhooks"] });
      setWebhookDialog(false);
      setWebhookForm(emptyWebhookForm);
      setEditingWebhook(null);
    },
  });

  const deleteWebhookMutation = useMutation({
    mutationFn: (id: number) => webhookService.delete(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["webhooks"] }),
  });

  const sendAllMutation = useMutation({
    mutationFn: () => webhookService.sendAllDevices(),
    onSuccess: (data) => setBulkResult(describeBulkResult(data)),
    onError: () => setBulkResult({ tone: "warning", text: "No se pudo completar el envío. Intentá de nuevo." }),
  });

  const openCreateDialog = () => {
    setEditingWebhook(null);
    setWebhookForm(emptyWebhookForm);
    setRemoveSecret(false);
    setWebhookDialog(true);
  };

  const openEditDialog = (wh: WebhookConfig) => {
    setEditingWebhook(wh);
    // La API no devuelve el secreto: el campo arranca vacio y vacio = conservarlo
    setWebhookForm({ name: wh.name, url: wh.url, events: wh.events, enabled: wh.enabled, secret: "" });
    setRemoveSecret(false);
    setWebhookDialog(true);
  };

  const handleWebhookSubmit = () => {
    if (editingWebhook) {
      updateWebhookMutation.mutate({
        id: editingWebhook.id,
        data: buildWebhookPayload(webhookForm, true, removeSecret),
      });
    } else {
      createWebhookMutation.mutate(buildWebhookPayload(webhookForm, false) as WebhookConfigCreate);
    }
  };

  const toggleEvent = (event: WebhookEvent) => {
    setWebhookForm((prev) => ({
      ...prev,
      events: prev.events.includes(event)
        ? prev.events.filter((e) => e !== event)
        : [...prev.events, event],
    }));
  };

  const handleFileSelect = (file: File) => {
    setSelectedFile(file);
    setPreview(null);
  };

  const handlePreview = () => {
    if (selectedFile) {
      previewMutation.mutate({ entityType: selectedEntityType, file: selectedFile });
    }
  };

  const handleImport = (dryRun: boolean = false) => {
    if (selectedFile) {
      importMutation.mutate({
        entityType: selectedEntityType,
        file: selectedFile,
        mergeMode,
        dryRun,
      });
    }
  };

  const handleExport = (format: "csv" | "json") => {
    if (selectedEntityType === "credentials") {
      const ok = confirm(
        "El archivo contiene las contraseñas en texto plano. " +
        "Guárdelo en un lugar seguro y elimínelo cuando ya no lo necesite. ¿Continuar?"
      );
      if (ok) credentialsExportMutation.mutate();
      return;
    }
    exportMutation.mutate({
      entityType: selectedEntityType,
      format,
    });
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    
    const files = e.dataTransfer.files;
    if (files.length > 0) {
      const file = files[0];
      if (file.name.endsWith('.csv') || file.name.endsWith('.json')) {
        handleFileSelect(file);
      } else {
        alert("Por favor, seleccione un archivo CSV o JSON");
      }
    }
  };

  const entityIcons: Record<string, any> = {
    devices: Database,
    subnets: FileSpreadsheet,
    users: Users,
    locations: Database,
    sectors: Database,
    instalaciones: Database,
    interfaces: Database,
    switches: Database,
    vlans: Database,
    asset_types: Database,
    network_levels: Database,
  };

  const EntityIcon = entityIcons[selectedEntityType] || Database;

  return (
    <div className="min-h-screen bg-background">
      <div className="container mx-auto p-6">
        <div className="flex items-center gap-3 mb-6">
          <Upload className="h-8 w-8" />
          <h1 className="text-3xl font-bold">{t("importExport.title")}</h1>
        </div>

        <Tabs defaultValue="import" className="space-y-6">
          <TabsList>
            <TabsTrigger value="import" className="flex items-center gap-2">
              <Upload className="h-4 w-4" />
              {t("importExport.import")}
            </TabsTrigger>
            <TabsTrigger value="export" className="flex items-center gap-2">
              <Download className="h-4 w-4" />
              {t("importExport.export")}
            </TabsTrigger>
            <TabsTrigger value="webhooks" className="flex items-center gap-2">
              <Webhook className="h-4 w-4" />
              Webhooks
            </TabsTrigger>
          </TabsList>

          <TabsContent value="import">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              {/* Panel de Importación */}
              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    <Upload className="h-5 w-5" />
                    {t("importExport.import")}
                  </CardTitle>
                  <CardDescription>
                    {t("importExport.importDesc")}
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-6">
                  {/* Selección de Entidad */}
                  <div>
                    <label className="text-sm font-medium mb-2 block">{t("importExport.entityType")}</label>
                    <Select value={selectedEntityType} onValueChange={setSelectedEntityType}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="devices">{t("importExport.entities.devices")}</SelectItem>
                        <SelectItem value="devices_report">{t("importExport.entities.devices_report")}</SelectItem>
                        <SelectItem value="subnets">{t("importExport.entities.subnets")}</SelectItem>
                        <SelectItem value="users">{t("importExport.entities.users")}</SelectItem>
                        <SelectItem value="locations">{t("importExport.entities.locations")}</SelectItem>
                        <SelectItem value="sectors">{t("importExport.entities.sectors")}</SelectItem>
                        <SelectItem value="instalaciones">{t("importExport.entities.instalaciones")}</SelectItem>
                        <SelectItem value="interfaces">{t("importExport.entities.interfaces")}</SelectItem>
                        <SelectItem value="switches">{t("importExport.entities.switches")}</SelectItem>
                        <SelectItem value="vlans">{t("importExport.entities.vlans")}</SelectItem>
                        <SelectItem value="asset_types">{t("importExport.entities.asset_types")}</SelectItem>
                        <SelectItem value="network_levels">{t("importExport.entities.network_levels")}</SelectItem>
                        <SelectItem value="credentials">{t("importExport.entities.credentials")}</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  {/* Upload de Archivo */}
                  <div>
                    <label className="text-sm font-medium mb-2 block">{t("importExport.dataFile")}</label>
                    <div
                      className={`border-2 border-dashed rounded-lg p-8 text-center transition-colors ${
                        isDragging
                          ? "border-primary bg-primary/10"
                          : "border-muted-foreground/25"
                      }`}
                      onDragOver={handleDragOver}
                      onDragLeave={handleDragLeave}
                      onDrop={handleDrop}
                    >
                      <input
                        ref={fileInputRef}
                        type="file"
                        accept=".csv,.json"
                        onChange={(e) => {
                          const file = e.target.files?.[0];
                          if (file) handleFileSelect(file);
                        }}
                        className="hidden"
                      />
                      
                      <EntityIcon className="h-12 w-12 mx-auto mb-4 text-muted-foreground" />
                      
                      {selectedFile ? (
                        <div className="space-y-2">
                          <p className="font-medium">{selectedFile.name}</p>
                          <p className="text-sm text-muted-foreground">
                            {(selectedFile.size / 1024).toFixed(2)} KB
                          </p>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => {
                              setSelectedFile(null);
                              setPreview(null);
                              if (fileInputRef.current) {
                                fileInputRef.current.value = "";
                              }
                            }}
                          >
                            Cambiar archivo
                          </Button>
                        </div>
                      ) : (
                        <div className="space-y-4">
                          <p className="text-muted-foreground">
                            Arrastre un archivo CSV o JSON aquí, o haga clic para seleccionar
                          </p>
                          <Button
                            variant="outline"
                            onClick={() => fileInputRef.current?.click()}
                          >
                            <FileText className="h-4 w-4 mr-2" />
                            Seleccionar Archivo
                          </Button>
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Modo de Importación */}
                  <div>
                    <label className="text-sm font-medium mb-2 block">Modo de Importación</label>
                    <Select value={mergeMode ? "merge" : "replace"} onValueChange={(value) => setMergeMode(value === "merge")}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="merge">Combinar (Merge)</SelectItem>
                        <SelectItem value="replace">Reemplazar (Replace)</SelectItem>
                      </SelectContent>
                    </Select>
                    <p className="text-xs text-muted-foreground mt-1">
                      {mergeMode 
                        ? "Agrega nuevos datos y actualiza existentes" 
                        : "Elimina todos los datos existentes y reemplaza"
                      }
                    </p>
                  </div>

                  {/* Botones de Acción */}
                  <div className="flex gap-3">
                    <Button
                      variant="outline"
                      onClick={handlePreview}
                      disabled={!selectedFile || previewMutation.isPending}
                    >
                      {previewMutation.isPending ? (
                        <>
                          <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                          Previsualizando...
                        </>
                      ) : (
                        <>
                          <Eye className="h-4 w-4 mr-2" />
                          Previsualizar
                        </>
                      )}
                    </Button>

                    <Button
                      onClick={() => handleImport(false)}
                      disabled={!selectedFile || !preview || importMutation.isPending}
                    >
                      {importMutation.isPending ? (
                        <>
                          <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                          Importando...
                        </>
                      ) : (
                        <>
                          <Upload className="h-4 w-4 mr-2" />
                          Importar Datos
                        </>
                      )}
                    </Button>
                  </div>
                </CardContent>
              </Card>

              {/* Panel de Preview */}
              {preview && (
                <Card>
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2">
                      <Eye className="h-5 w-5" />
                      Previsualización de Importación
                    </CardTitle>
                    <CardDescription>
                      Revisión de datos antes de la importación.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    {/* Estadísticas */}
                    <div className="grid grid-cols-4 gap-4">
                      <div className="text-center">
                        <div className="text-2xl font-bold">{preview.total_rows}</div>
                        <div className="text-sm text-muted-foreground">Total</div>
                      </div>
                      <div className="text-center">
                        <div className="text-2xl font-bold text-green-600">{preview.valid_rows}</div>
                        <div className="text-sm text-muted-foreground">Válidos</div>
                      </div>
                      <div className="text-center">
                        <div className="text-2xl font-bold text-yellow-600">{preview.warnings}</div>
                        <div className="text-sm text-muted-foreground">Advertencias</div>
                      </div>
                      <div className="text-center">
                        <div className="text-2xl font-bold text-red-600">{preview.errors}</div>
                        <div className="text-sm text-muted-foreground">Errores</div>
                      </div>
                    </div>

                    {/* Barra de Progreso */}
                    <div>
                      <div className="flex justify-between text-sm mb-2">
                        <span>Calidad de Datos</span>
                        <span>{Math.round((preview.valid_rows / preview.total_rows) * 100)}%</span>
                      </div>
                      <Progress value={(preview.valid_rows / preview.total_rows) * 100} />
                    </div>

                    {/* Tabla de Preview */}
                    <div className="border rounded-md">
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead className="w-16">#</TableHead>
                            <TableHead>Estado</TableHead>
                            <TableHead>Datos</TableHead>
                            <TableHead>Mensaje</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {preview.items.slice(0, 10).map((item, index) => (
                            <TableRow key={index}>
                              <TableCell className="font-medium">{item.row_number}</TableCell>
                              <TableCell>
                                <Badge
                                  variant={
                                    item.status === "valid"
                                      ? "default"
                                      : item.status === "warning"
                                      ? "secondary"
                                      : "destructive"
                                  }
                                >
                                  {item.status === "valid" && <CheckCircle className="h-3 w-3 mr-1" />}
                                  {item.status === "warning" && <AlertTriangle className="h-3 w-3 mr-1" />}
                                  {item.status === "error" && <AlertTriangle className="h-3 w-3 mr-1" />}
                                  {item.status}
                                </Badge>
                              </TableCell>
                              <TableCell>
                                <div className="max-w-xs truncate text-sm">
                                  {JSON.stringify(item.data, null, 2)}
                                </div>
                              </TableCell>
                              <TableCell className="text-sm">
                                {item.message || "-"}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                      {preview.items.length > 10 && (
                        <div className="text-center p-2 text-sm text-muted-foreground">
                          Mostrando 10 de {preview.items.length} filas
                        </div>
                      )}
                    </div>

                    {/* Alerta de Errores */}
                    {preview.errors > 0 && (
                      <Alert className="border-red-200 bg-red-50">
                        <AlertTriangle className="h-4 w-4 text-red-600" />
                        <AlertDescription className="text-red-800">
                          Se encontraron {preview.errors} errores. Corrija los problemas antes de importar.
                        </AlertDescription>
                      </Alert>
                    )}
                  </CardContent>
                </Card>
              )}
            </div>
          </TabsContent>

          <TabsContent value="export">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Download className="h-5 w-5" />
                  Exportar Datos
                </CardTitle>
                <CardDescription>
                  Exporte datos a archivos CSV o JSON.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  {/* Selección de Entidad */}
                  <div>
                    <label className="text-sm font-medium mb-2 block">Tipo de Entidad</label>
                    <Select value={selectedEntityType} onValueChange={setSelectedEntityType}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="devices">Dispositivos</SelectItem>
                        <SelectItem value="devices_report">Dispositivos (reporte legible: nombre, ubicación, IP, subred, etc.)</SelectItem>
                        <SelectItem value="subnets">Subredes</SelectItem>
                        <SelectItem value="users">Usuarios</SelectItem>
                        <SelectItem value="locations">Ubicaciones</SelectItem>
                        <SelectItem value="sectors">Locaciones (Sectores)</SelectItem>
                        <SelectItem value="instalaciones">Instalaciones</SelectItem>
                        <SelectItem value="interfaces">Interfaces de Red</SelectItem>
                        <SelectItem value="switches">Switches</SelectItem>
                        <SelectItem value="vlans">VLANs</SelectItem>
                        <SelectItem value="asset_types">Tipos de Activo</SelectItem>
                        <SelectItem value="network_levels">Niveles de Red</SelectItem>
                        <SelectItem value="credentials">Credenciales de acceso (dispositivo, IP, subred, usuario y contraseña)</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  {/* Formato de Exportación */}
                  <div>
                    <label className="text-sm font-medium mb-2 block">Formato de Archivo</label>
                    <Select defaultValue="csv">
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="csv">CSV (Excel)</SelectItem>
                        <SelectItem value="json">JSON (Programático)</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </div>

                {/* Botones de Exportación */}
                <div className="flex gap-3">
                  <Button
                    onClick={() => handleExport("csv")}
                    disabled={exportMutation.isPending || credentialsExportMutation.isPending}
                  >
                    {exportMutation.isPending || credentialsExportMutation.isPending ? (
                      <>
                        <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                        Exportando...
                      </>
                    ) : (
                      <>
                        <FileSpreadsheet className="h-4 w-4 mr-2" />
                        Exportar CSV
                      </>
                    )}
                  </Button>

                  <Button
                    variant="outline"
                    onClick={() => handleExport("json")}
                    disabled={
                      exportMutation.isPending ||
                      credentialsExportMutation.isPending ||
                      selectedEntityType === "credentials"
                    }
                  >
                    {exportMutation.isPending ? (
                      <>
                        <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                        Exportando...
                      </>
                    ) : (
                      <>
                        <FileText className="h-4 w-4 mr-2" />
                        Exportar JSON
                      </>
                    )}
                  </Button>
                </div>

                {/* Información Adicional */}
                <div className="bg-muted p-4 rounded-lg">
                  <h4 className="font-medium mb-2">Información de Exportación</h4>
                  <ul className="text-sm text-muted-foreground space-y-1">
                    <li>• CSV: separado por punto y coma (;), se abre directo en columnas en Excel en español</li>
                    <li>• La importación acepta CSV separados por punto y coma o por coma</li>
                    <li>• JSON: Formato estructurado para integración con otros sistemas</li>
                    <li>• Todos los campos serán incluidos en la exportación</li>
                    <li>• Los archivos se descargan automáticamente con timestamp</li>
                    <li>• Credenciales: solo CSV, con contraseñas descifradas; no se guarda copia en el servidor y queda registrado en auditoría</li>
                  </ul>
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          {/* ======== WEBHOOKS TAB ======== */}
          <TabsContent value="webhooks" className="space-y-4">
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle>Webhooks de integración</CardTitle>
                    <CardDescription>
                      Configura URLs para recibir notificaciones cuando se crean, actualizan o eliminan dispositivos.
                      Compatible con Zabbix, servicios REST y cualquier receptor HTTP.
                    </CardDescription>
                  </div>
                  <Button onClick={openCreateDialog} className="gap-2">
                    <Plus className="h-4 w-4" />
                    Nuevo webhook
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                {/* Bulk send button */}
                <div className="flex items-center gap-3 p-4 rounded-lg border bg-muted/40">
                  <div className="flex-1">
                    <p className="text-sm font-medium">Sincronizar todos los dispositivos</p>
                    <p className="text-xs text-muted-foreground">
                      Envía todos los dispositivos existentes a los webhooks habilitados (evento device.created).
                    </p>
                  </div>
                  <Button
                    variant="outline"
                    className="gap-2"
                    onClick={() => { setBulkResult(null); sendAllMutation.mutate(); }}
                    disabled={sendAllMutation.isPending || webhooks.filter(w => w.enabled).length === 0}
                  >
                    {sendAllMutation.isPending ? (
                      <RefreshCw className="h-4 w-4 animate-spin" />
                    ) : (
                      <Send className="h-4 w-4" />
                    )}
                    Enviar todos a Zabbix
                  </Button>
                </div>

                {bulkResult && (
                  <Alert
                    className={bulkResult.tone === "warning"
                      ? "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-200"
                      : undefined}
                  >
                    {bulkResult.tone === "warning"
                      ? <AlertTriangle className="h-4 w-4" />
                      : <CheckCircle className="h-4 w-4" />}
                    <AlertDescription>{bulkResult.text}</AlertDescription>
                  </Alert>
                )}

                {/* Webhooks list */}
                {webhooksLoading ? (
                  <div className="text-center text-muted-foreground py-8">Cargando...</div>
                ) : webhooks.length === 0 ? (
                  <div className="text-center text-muted-foreground py-8 border rounded-lg">
                    <Webhook className="h-10 w-10 mx-auto mb-2 opacity-30" />
                    <p>No hay webhooks configurados.</p>
                    <p className="text-xs mt-1">Hacé clic en &quot;Nuevo webhook&quot; para agregar uno.</p>
                  </div>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Nombre</TableHead>
                        <TableHead>URL</TableHead>
                        <TableHead>Eventos</TableHead>
                        <TableHead>Activo</TableHead>
                        <TableHead className="w-24">Acciones</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {webhooks.map((wh) => (
                        <TableRow key={wh.id}>
                          <TableCell className="font-medium">{wh.name}</TableCell>
                          <TableCell className="text-xs text-muted-foreground max-w-xs truncate">{wh.url}</TableCell>
                          <TableCell>
                            <div className="flex flex-wrap gap-1">
                              {wh.events.map((ev) => (
                                <Badge key={ev} variant="secondary" className="text-xs">{ev}</Badge>
                              ))}
                            </div>
                          </TableCell>
                          <TableCell>
                            <Switch
                              checked={wh.enabled}
                              onCheckedChange={(checked) =>
                                updateWebhookMutation.mutate({ id: wh.id, data: { ...wh, enabled: checked } })
                              }
                            />
                          </TableCell>
                          <TableCell>
                            <div className="flex gap-1">
                              <Button size="sm" variant="ghost" className="h-7 w-7 p-0" onClick={() => openEditDialog(wh)}>
                                <Pencil className="h-3.5 w-3.5" />
                              </Button>
                              <Button
                                size="sm"
                                variant="ghost"
                                className="h-7 w-7 p-0 text-destructive hover:text-destructive"
                                onClick={() => { if (confirm("¿Eliminar este webhook?")) deleteWebhookMutation.mutate(wh.id); }}
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </Button>
                            </div>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}

                {/* Info */}
                <div className="bg-muted p-4 rounded-lg text-sm text-muted-foreground space-y-1">
                  <p className="font-medium text-foreground mb-2">Formato del payload (JSON POST):</p>
                  <pre className="text-xs bg-background rounded p-2 overflow-x-auto">{`{
  "event": "device.created",
  "timestamp": "2026-01-01T10:00:00Z",
  "data": {
    "id": 1, "name": "Switch-001",
    "hostname": "192.168.1.1",
    "model": "Cisco 2960", "brand": "Cisco",
    "part_number": "WS-C2960-24TT-L",
    "location": "Planta 1", "sector": "Sala Eléctrica",
    "interfaces": [{ "ip_address": "192.168.1.1", ... }]
  }
}`}</pre>
                  <p className="text-xs mt-2">Si configurás un secreto, se incluye la firma HMAC-SHA256 en el header <code>X-Webhook-Secret</code>.</p>
                </div>
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>

        {/* Webhook Dialog */}
        <Dialog open={webhookDialog} onOpenChange={setWebhookDialog}>
          <DialogContent className="max-w-md">
            <DialogHeader>
              <DialogTitle>{editingWebhook ? "Editar webhook" : "Nuevo webhook"}</DialogTitle>
            </DialogHeader>
            <div className="space-y-4 py-2">
              <div className="space-y-1.5">
                <Label>Nombre</Label>
                <Input
                  placeholder="Ej: Zabbix producción"
                  value={webhookForm.name}
                  onChange={(e) => setWebhookForm((p) => ({ ...p, name: e.target.value }))}
                />
              </div>
              <div className="space-y-1.5">
                <Label>URL del endpoint</Label>
                <Input
                  placeholder="http://zabbix-server/api/webhook"
                  value={webhookForm.url}
                  onChange={(e) => setWebhookForm((p) => ({ ...p, url: e.target.value }))}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Eventos</Label>
                <div className="space-y-2">
                  {WEBHOOK_EVENTS.map((ev) => (
                    <div key={ev.value} className="flex items-center gap-2">
                      <Checkbox
                        id={ev.value}
                        checked={webhookForm.events.includes(ev.value)}
                        onCheckedChange={() => toggleEvent(ev.value)}
                      />
                      <label htmlFor={ev.value} className="text-sm cursor-pointer">{ev.label}</label>
                    </div>
                  ))}
                </div>
              </div>
              <div className="space-y-1.5">
                <Label>Secreto HMAC (opcional)</Label>
                <Input
                  type="password"
                  autoComplete="new-password"
                  placeholder={
                    editingWebhook?.has_secret
                      ? "Configurado: dejar vacío para conservarlo"
                      : "Dejar vacío para no firmar"
                  }
                  value={webhookForm.secret ?? ""}
                  disabled={removeSecret}
                  onChange={(e) => setWebhookForm((p) => ({ ...p, secret: e.target.value }))}
                />
                {editingWebhook?.has_secret && (
                  <div className="flex items-center gap-2 pt-1">
                    <Checkbox
                      id="remove-secret"
                      checked={removeSecret}
                      onCheckedChange={(v) => setRemoveSecret(v === true)}
                    />
                    <label htmlFor="remove-secret" className="text-sm cursor-pointer">
                      Quitar el secreto (dejar de firmar)
                    </label>
                  </div>
                )}
              </div>
              <div className="flex items-center gap-2">
                <Switch
                  checked={webhookForm.enabled}
                  onCheckedChange={(v) => setWebhookForm((p) => ({ ...p, enabled: v }))}
                />
                <Label>Habilitado</Label>
              </div>
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setWebhookDialog(false)}>Cancelar</Button>
              <Button
                onClick={handleWebhookSubmit}
                disabled={!webhookForm.name || !webhookForm.url || webhookForm.events.length === 0 || createWebhookMutation.isPending || updateWebhookMutation.isPending}
              >
                {editingWebhook ? "Guardar cambios" : "Crear webhook"}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </div>
    </div>
  );
}