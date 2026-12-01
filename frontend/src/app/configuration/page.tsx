"use client";

import { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { configService, backupService } from "@/lib/services";
import { DatabaseConfigResponse, DatabaseConfigUpdate, ConnectionTest, BackupConfigUpdate, MigrationResult, DualWriteStatus } from "@/types";
import { format } from "date-fns";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Database, Shield, AlertTriangle, CheckCircle, Settings, Download, RefreshCw, Trash2, Clock, HardDrive, Calendar, Palette, PanelLeft, PanelTop, Sun, Moon, Mail, Phone, ExternalLink } from "lucide-react";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useNavLayout } from "@/lib/use-nav-layout";
import { useTheme } from "@/lib/use-theme";
import { cn } from "@/lib/utils";
import { useTranslation } from "@/i18n/i18n-provider";

export default function ConfigurationPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [showRestartWarning, setShowRestartWarning] = useState(false);
  // Borrador local del cron: se guarda al salir del campo (o Enter), no en
  // cada tecla. El backend valida la expresion y rechaza los estados
  // intermedios ("0 2 *"), asi que guardar por tecla impedia escribirla.
  const [cronDraft, setCronDraft] = useState<string | null>(null);
  const [cronError, setCronError] = useState<string | null>(null);
  const { layout: navLayout, setLayout: setNavLayout } = useNavLayout();
  const { theme, setTheme } = useTheme();

  const { data: config, isLoading } = useQuery({
    queryKey: ["database-config"],
    queryFn: () => configService.getDatabaseConfig(),
  });

  // Backup queries
  const { data: backupList, isLoading: backupsLoading } = useQuery({
    queryKey: ["backups"],
    queryFn: () => backupService.getBackups(),
  });

  const { data: backupConfig } = useQuery({
    queryKey: ["backup-config"],
    queryFn: () => backupService.getConfig(),
  });

  const { data: dualWriteStatus } = useQuery({
    queryKey: ["dual-write-status"],
    queryFn: () => configService.getDualWriteStatus(),
  });

  const [formData, setFormData] = useState<DatabaseConfigUpdate>({
    type: "sqlite",
    name: "ipcontroller",
    host: "",
    port: 5432,
    user: "",
    password: "",
  });

  const [testResult, setTestResult] = useState<ConnectionTest | null>(null);
  const [isTesting, setIsTesting] = useState(false);

  useEffect(() => {
    if (config) {
      setFormData({
        type: config.type as "sqlite" | "postgresql",
        name: config.name,
        host: config.host || "",
        port: config.port || 5432,
        user: config.user || "",
        // La API no devuelve la contrasena: vacia significa "conservar la guardada"
        password: "",
      });
    }
  }, [config]);

  const testConnectionMutation = useMutation({
    mutationFn: (config: DatabaseConfigUpdate) => 
      configService.testDatabaseConnection(config),
    onSuccess: (result) => {
      setTestResult(result);
    },
  });

  const updateConfigMutation = useMutation({
    mutationFn: (config: DatabaseConfigUpdate) => 
      configService.updateDatabaseConfig(config),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["database-config"] });
      setShowRestartWarning(true);
      setTimeout(() => setShowRestartWarning(false), 10000);
    },
  });

  const backupMutation = useMutation({
    mutationFn: () => configService.createDatabaseBackup(),
    onSuccess: (result) => {
      alert(`Backup creado exitosamente: ${result.backup_file}`);
    },
    onError: (error) => {
      alert(`Error al crear backup: ${error}`);
    },
  });

  const [migrationResult, setMigrationResult] = useState<MigrationResult | null>(null);
  const [migrationError, setMigrationError] = useState<string | null>(null);

  const migrateMutation = useMutation({
    mutationFn: (config: DatabaseConfigUpdate) =>
      configService.migrateDatabase(config),
    onSuccess: (result) => {
      setMigrationResult(result);
      setMigrationError(null);
      setShowRestartWarning(true);
    },
    onError: (error: any) => {
      setMigrationResult(null);
      setMigrationError(error?.response?.data?.detail || error?.message || "Error desconocido durante la migración.");
    },
  });

  const [dualWriteResult, setDualWriteResult] = useState<MigrationResult | null>(null);
  const [dualWriteError, setDualWriteError] = useState<string | null>(null);

  const enableDualWriteMutation = useMutation({
    mutationFn: (config: DatabaseConfigUpdate) => configService.enableDualWrite(config),
    onSuccess: (result) => {
      setDualWriteResult(result);
      setDualWriteError(null);
      setShowRestartWarning(true);
      queryClient.invalidateQueries({ queryKey: ["dual-write-status"] });
    },
    onError: (error: any) => {
      setDualWriteResult(null);
      setDualWriteError(error?.response?.data?.detail || error?.message || "No se pudo habilitar la escritura dual.");
    },
  });

  const disableDualWriteMutation = useMutation({
    mutationFn: () => configService.disableDualWrite(),
    onSuccess: (result) => {
      alert(result.message);
      queryClient.invalidateQueries({ queryKey: ["dual-write-status"] });
    },
  });

  const resyncDualWriteMutation = useMutation({
    mutationFn: () => configService.resyncDualWrite(),
    onSuccess: (result) => {
      setDualWriteResult(result);
      setDualWriteError(null);
      queryClient.invalidateQueries({ queryKey: ["dual-write-status"] });
    },
    onError: (error: any) => {
      setDualWriteResult(null);
      setDualWriteError(error?.response?.data?.detail || error?.message || "Falló la resincronización.");
    },
  });

  const cutoverMutation = useMutation({
    mutationFn: () => configService.cutoverDatabase(),
    onSuccess: (result) => {
      alert(result.message);
      setShowRestartWarning(true);
      queryClient.invalidateQueries({ queryKey: ["dual-write-status"] });
      queryClient.invalidateQueries({ queryKey: ["database-config"] });
    },
    onError: (error: any) => {
      alert(error?.response?.data?.detail || error?.message || "No se pudo finalizar el corte.");
    },
  });

  // New backup mutations
  const createBackupMutation = useMutation({
    mutationFn: () => backupService.createBackup(),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["backups"] });
      alert(result.message);
    },
    onError: (error: Error) => {
      alert(`Error: ${error.message}`);
    },
  });

  const deleteBackupMutation = useMutation({
    mutationFn: (id: number) => backupService.deleteBackup(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["backups"] });
    },
  });

  const updateBackupConfigMutation = useMutation({
    mutationFn: (data: BackupConfigUpdate) => backupService.updateConfig(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["backup-config"] });
    },
  });

  const handleDownloadBackup = async (id: number, filename: string) => {
    try {
      const blob = await backupService.downloadBackup(id);
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      document.body.removeChild(a);
    } catch (error) {
      alert("Error downloading backup");
    }
  };

  const handleTestConnection = async () => {
    setIsTesting(true);
    try {
      await testConnectionMutation.mutateAsync(formData);
    } finally {
      setIsTesting(false);
    }
  };

  const handleUpdateConfig = () => {
    updateConfigMutation.mutate(formData);
  };

  const handleBackup = () => {
    if (confirm(t("config.confirmBackup"))) {
      backupMutation.mutate();
    }
  };

  const handleMigrate = () => {
    if (confirm(
      `Esto va a crear el esquema completo en la base ${formData.type} destino y copiar ` +
      `todos los datos de la base ${config?.current_type} actual (se crea un backup de la ` +
      `base actual antes de empezar). Si algo falla, no se modifica nada y la app sigue ` +
      `usando la base original. Si termina bien, vas a tener que reiniciar ` +
      `el backend para que empiece a usar ${formData.type}. ¿Continuar?`
    )) {
      migrateMutation.mutate(formData);
    }
  };

  const handleEnableDualWrite = () => {
    if (confirm(
      `Esto va a copiar todos los datos actuales a la base ${formData.type} configurada arriba ` +
      `y, a partir de que reinicies el backend, cada escritura se va a replicar tambien ahi. ` +
      `${config?.current_type} sigue siendo la base real durante este periodo -- si la replica ` +
      `falla, la app sigue funcionando normal, solo queda logueado el error. ¿Continuar?`
    )) {
      enableDualWriteMutation.mutate(formData);
    }
  };

  const handleDisableDualWrite = () => {
    if (confirm("Esto apaga la escritura dual. La base secundaria deja de recibir cambios. ¿Continuar?")) {
      disableDualWriteMutation.mutate();
    }
  };

  const handleCutover = () => {
    if (confirm(
      "Esto hace que PostgreSQL pase a ser la base principal. A partir de reiniciar el " +
      "backend, SQLite deja de recibir escrituras. ¿Continuar?"
    )) {
      cutoverMutation.mutate();
    }
  };

  if (isLoading) {
    return <div className="min-h-screen flex items-center justify-center">{t("common.loading")}</div>;
  }

  return (
    <div className="min-h-screen bg-background">
      <div className="container mx-auto p-6">
        <div className="flex items-center gap-3 mb-6">
          <Settings className="h-8 w-8" />
          <h1 className="text-3xl font-bold">{t("config.title")}</h1>
        </div>

        {/* Alerta de reinicio */}
        {showRestartWarning && (
          <Alert className="mb-6 border-orange-200 bg-orange-50">
            <RefreshCw className="h-4 w-4" />
            <AlertDescription className="text-orange-800">
              <strong>{t("config.restartRequired")}</strong> {t("config.restartMessage")}
            </AlertDescription>
          </Alert>
        )}

        <Tabs defaultValue="database" className="space-y-6">
          <TabsList>
            <TabsTrigger value="database" className="flex items-center gap-2">
              <Database className="h-4 w-4" />
              {t("config.database")}
            </TabsTrigger>
            <TabsTrigger value="backup" className="flex items-center gap-2">
              <Download className="h-4 w-4" />
              {t("config.manualBackup")}
            </TabsTrigger>
            <TabsTrigger value="auto-backup" className="flex items-center gap-2">
              <Calendar className="h-4 w-4" />
              {t("config.autoBackups")}
            </TabsTrigger>
            <TabsTrigger value="appearance" className="flex items-center gap-2">
              <Palette className="h-4 w-4" />
              {t("config.appearance")}
            </TabsTrigger>
            <TabsTrigger value="contact" className="flex items-center gap-2">
              <Mail className="h-4 w-4" />
              {t("config.contact")}
            </TabsTrigger>
          </TabsList>

          <TabsContent value="database">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Database className="h-5 w-5" />
                  Configuración de Base de Datos
                </CardTitle>
                <CardDescription>
                  Configure la conexión a la base de datos. Los cambios requieren reinicio del servicio.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  {/* Tipo de Base de Datos */}
                  <div>
                    <label className="text-sm font-medium mb-2 block">Tipo de Base de Datos</label>
                    <Select 
                      value={formData.type} 
                      onValueChange={(value: "sqlite" | "postgresql") => 
                        setFormData({ ...formData, type: value })
                      }
                    >
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="sqlite">SQLite (Local)</SelectItem>
                        <SelectItem value="postgresql">PostgreSQL (Servidor)</SelectItem>
                      </SelectContent>
                    </Select>
                    <p className="text-xs text-muted-foreground mt-1">
                      {formData.type === "sqlite" 
                        ? "Base de datos local en archivo" 
                        : "Base de datos en servidor remoto"
                      }
                    </p>
                  </div>

                  {/* Nombre de Base de Datos */}
                  <div>
                    <label className="text-sm font-medium mb-2 block">Nombre de Base de Datos</label>
                    <Input
                      value={formData.name}
                      onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                      placeholder={formData.type === "sqlite" ? "ipcontroller.db" : "ipcontroller"}
                    />
                    <p className="text-xs text-muted-foreground mt-1">
                      {formData.type === "sqlite" 
                        ? "Nombre del archivo .db" 
                        : "Nombre de la base de datos"
                      }
                    </p>
                  </div>

                  {/* Configuración PostgreSQL (solo visible cuando se selecciona) */}
                  {formData.type === "postgresql" && (
                    <>
                      <div>
                        <label className="text-sm font-medium mb-2 block">Servidor (Host)</label>
                        <Input
                          value={formData.host}
                          onChange={(e) => setFormData({ ...formData, host: e.target.value })}
                          placeholder="localhost"
                        />
                      </div>

                      <div>
                        <label className="text-sm font-medium mb-2 block">Puerto</label>
                        <Input
                          type="number"
                          value={formData.port}
                          onChange={(e) => setFormData({ ...formData, port: parseInt(e.target.value) || 5432 })}
                          placeholder="5432"
                        />
                      </div>

                      <div>
                        <label className="text-sm font-medium mb-2 block">Usuario</label>
                        <Input
                          value={formData.user}
                          onChange={(e) => setFormData({ ...formData, user: e.target.value })}
                          placeholder="postgres"
                        />
                      </div>

                      <div>
                        <label className="text-sm font-medium mb-2 block">Contraseña</label>
                        <Input
                          type="password"
                          value={formData.password}
                          onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                          placeholder={
                            config?.has_password
                              ? "Guardada: dejar vacío para conservarla"
                              : "Contraseña del usuario"
                          }
                        />
                      </div>
                    </>
                  )}
                </div>

                {/* Resultado de prueba de conexión */}
                {testResult && (
                  <Alert className={testResult.success ? "border-green-200 bg-green-50" : "border-red-200 bg-red-50"}>
                    {testResult.success ? (
                      <CheckCircle className="h-4 w-4 text-green-600" />
                    ) : (
                      <AlertTriangle className="h-4 w-4 text-red-600" />
                    )}
                    <AlertDescription className={testResult.success ? "text-green-800" : "text-red-800"}>
                      <strong>{testResult.success ? "Conexión Exitosa" : "Error de Conexión"}</strong>
                      <br />
                      {testResult.message}
                      {testResult.details && (
                        <div className="mt-2 text-sm">
                          {Object.entries(testResult.details).map(([key, value]) => (
                            <div key={key}><strong>{key}:</strong> {value}</div>
                          ))}
                        </div>
                      )}
                    </AlertDescription>
                  </Alert>
                )}

                {/* Botones de acción */}
                <div className="flex gap-3">
                  <Button
                    variant="outline"
                    onClick={handleTestConnection}
                    disabled={isTesting || testConnectionMutation.isPending}
                  >
                    {isTesting ? (
                      <>
                        <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                        Probando...
                      </>
                    ) : (
                      <>
                        <Database className="h-4 w-4 mr-2" />
                        Probar Conexión
                      </>
                    )}
                  </Button>

                  <Button
                    onClick={handleUpdateConfig}
                    disabled={!testResult?.success || updateConfigMutation.isPending}
                  >
                    {updateConfigMutation.isPending ? (
                      <>
                        <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                        Guardando...
                      </>
                    ) : (
                      <>
                        <Shield className="h-4 w-4 mr-2" />
                        Guardar Configuración
                      </>
                    )}
                  </Button>
                </div>

                {/* Estado actual */}
                {config && (
                  <div className="mt-6 p-4 bg-muted rounded-lg">
                    <h4 className="font-medium mb-2">Estado Actual</h4>
                    <div className="grid grid-cols-2 md:grid-cols-3 gap-4 text-sm">
                      <div>
                        <span className="font-medium">Tipo Actual:</span>
                        <Badge variant="secondary" className="ml-2">{config.current_type}</Badge>
                      </div>
                      <div>
                        <span className="font-medium">Base de Datos:</span>
                        <span className="ml-2">{config.name}</span>
                      </div>
                      <div>
                        <span className="font-medium">Requiere Reinicio:</span>
                        <Badge variant={config.requires_restart ? "destructive" : "secondary"} className="ml-2">
                          {config.requires_restart ? "Sí" : "No"}
                        </Badge>
                      </div>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="backup">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    <Download className="h-5 w-5" />
                    Backup de Base de Datos
                  </CardTitle>
                  <CardDescription>
                    Cree backups completos de la base de datos actual antes de realizar cambios.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <p className="text-sm text-muted-foreground">
                    Se creará un backup completo en formato {config?.type === "sqlite" ? ".db" : ".sql"} 
                    con timestamp único.
                  </p>
                  <Button
                    onClick={handleBackup}
                    disabled={backupMutation.isPending}
                    className="w-full"
                  >
                    {backupMutation.isPending ? (
                      <>
                        <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                        Creando Backup...
                      </>
                    ) : (
                      <>
                        <Download className="h-4 w-4 mr-2" />
                        Crear Backup
                      </>
                    )}
                  </Button>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    <RefreshCw className="h-5 w-5" />
                    Migración de Datos
                  </CardTitle>
                  <CardDescription>
                    Migra todos los datos de la base actual a una base destino de otro tipo
                    (SQLite ↔ PostgreSQL, en cualquier sentido) -- crea el esquema completo
                    y copia cada fila.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  {formData.type === config?.current_type ? (
                    <p className="text-sm text-muted-foreground">
                      Elegí un tipo de base distinto al actual ({config?.current_type}) en la
                      pestaña &quot;Base de Datos&quot; para migrar.
                    </p>
                  ) : (
                    <p className="text-sm text-muted-foreground">
                      Configure primero la base destino en la pestaña &quot;Base de Datos&quot;
                      y probá la conexión, luego hacé clic aquí para migrar todos los datos.
                    </p>
                  )}
                  <Button
                    onClick={handleMigrate}
                    disabled={formData.type === config?.current_type || !testResult?.success || migrateMutation.isPending}
                    variant="outline"
                    className="w-full"
                  >
                    {migrateMutation.isPending ? (
                      <>
                        <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                        Migrando...
                      </>
                    ) : (
                      <>
                        <RefreshCw className="h-4 w-4 mr-2" />
                        Iniciar Migración
                      </>
                    )}
                  </Button>

                  {migrationError && (
                    <Alert className="border-red-200 bg-red-50">
                      <AlertTriangle className="h-4 w-4 text-red-600" />
                      <AlertDescription className="text-red-800">
                        <strong>La migración falló</strong>
                        <br />
                        {migrationError}
                      </AlertDescription>
                    </Alert>
                  )}

                  {migrationResult && (
                    <Alert className="border-green-200 bg-green-50">
                      <CheckCircle className="h-4 w-4 text-green-600" />
                      <AlertDescription className="text-green-800">
                        <strong>{migrationResult.message}</strong>
                        <div className="mt-2 max-h-48 overflow-y-auto text-sm">
                          <table className="w-full">
                            <tbody>
                              {migrationResult.tables.map((t) => (
                                <tr key={t.name}>
                                  <td className="pr-4">{t.name}</td>
                                  <td className="text-right">{t.rows} filas</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </AlertDescription>
                    </Alert>
                  )}
                </CardContent>
              </Card>
            </div>

            <Card className="mt-6">
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <RefreshCw className="h-5 w-5" />
                  Modo de transición (escritura dual)
                </CardTitle>
                <CardDescription>
                  Mientras validás PostgreSQL, dejá que la app siga escribiendo en SQLite
                  (base real) y replique cada cambio también a PostgreSQL. Si la réplica
                  falla, la app sigue funcionando normal -- no hay garantía de atomicidad
                  entre las dos bases.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {dualWriteStatus?.enabled ? (
                  <>
                    <Alert className="border-blue-200 bg-blue-50">
                      <CheckCircle className="h-4 w-4 text-blue-600" />
                      <AlertDescription className="text-blue-800">
                        <strong>Escritura dual habilitada</strong>
                        {dualWriteStatus.target && (
                          <div className="text-sm mt-1">
                            Destino: {dualWriteStatus.target.host}:{dualWriteStatus.target.port}/{dualWriteStatus.target.name}
                          </div>
                        )}
                      </AlertDescription>
                    </Alert>

                    {dualWriteStatus.last_error && (
                      <Alert className="border-orange-200 bg-orange-50">
                        <AlertTriangle className="h-4 w-4 text-orange-600" />
                        <AlertDescription className="text-orange-800">
                          <strong>Hay drift sin resolver</strong>
                          <div className="text-sm mt-1">
                            Último error ({dualWriteStatus.last_error_at}): {dualWriteStatus.last_error}
                          </div>
                        </AlertDescription>
                      </Alert>
                    )}

                    <div className="flex flex-wrap gap-3">
                      <Button
                        variant="outline"
                        onClick={() => resyncDualWriteMutation.mutate()}
                        disabled={resyncDualWriteMutation.isPending}
                      >
                        {resyncDualWriteMutation.isPending ? (
                          <><RefreshCw className="h-4 w-4 mr-2 animate-spin" />Resincronizando...</>
                        ) : (
                          <><RefreshCw className="h-4 w-4 mr-2" />Resincronizar</>
                        )}
                      </Button>
                      <Button
                        variant="outline"
                        onClick={handleDisableDualWrite}
                        disabled={disableDualWriteMutation.isPending}
                      >
                        Deshabilitar escritura dual
                      </Button>
                      <Button
                        onClick={handleCutover}
                        disabled={cutoverMutation.isPending}
                      >
                        {cutoverMutation.isPending ? (
                          <><RefreshCw className="h-4 w-4 mr-2 animate-spin" />Finalizando...</>
                        ) : (
                          `Finalizar corte a ${dualWriteStatus.target?.type || "la base secundaria"}`
                        )}
                      </Button>
                    </div>
                  </>
                ) : (
                  <>
                    {formData.type === config?.current_type ? (
                      <p className="text-sm text-muted-foreground">
                        Elegí un tipo de base distinto al actual ({config?.current_type}) en la
                        pestaña &quot;Base de Datos&quot; para habilitar la escritura dual hacia ahí.
                      </p>
                    ) : (
                      <p className="text-sm text-muted-foreground">
                        Configurá y probá la conexión a la base destino en la pestaña &quot;Base de Datos&quot;,
                        luego hacé clic acá para habilitar la escritura dual hacia ese destino.
                      </p>
                    )}
                    <Button
                      variant="outline"
                      onClick={handleEnableDualWrite}
                      disabled={formData.type === config?.current_type || !testResult?.success || enableDualWriteMutation.isPending}
                    >
                      {enableDualWriteMutation.isPending ? (
                        <><RefreshCw className="h-4 w-4 mr-2 animate-spin" />Habilitando...</>
                      ) : (
                        "Habilitar escritura dual"
                      )}
                    </Button>
                  </>
                )}

                {dualWriteError && (
                  <Alert className="border-red-200 bg-red-50">
                    <AlertTriangle className="h-4 w-4 text-red-600" />
                    <AlertDescription className="text-red-800">
                      <strong>Error</strong>
                      <br />
                      {dualWriteError}
                    </AlertDescription>
                  </Alert>
                )}

                {dualWriteResult && (
                  <Alert className="border-green-200 bg-green-50">
                    <CheckCircle className="h-4 w-4 text-green-600" />
                    <AlertDescription className="text-green-800">
                      <strong>{dualWriteResult.message}</strong>
                      <div className="mt-2 max-h-48 overflow-y-auto text-sm">
                        <table className="w-full">
                          <tbody>
                            {dualWriteResult.tables.map((t) => (
                              <tr key={t.name}>
                                <td className="pr-4">{t.name}</td>
                                <td className="text-right">{t.rows} filas</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </AlertDescription>
                  </Alert>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="auto-backup">
            <div className="space-y-6">
              {/* Backup Configuration */}
              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    <Settings className="h-5 w-5" />
                    Configuración de Backup Automático
                  </CardTitle>
                  <CardDescription>
                    Configura los backups automáticos programados
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  {backupConfig && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                      <div className="flex items-center justify-between">
                        <div>
                          <Label htmlFor="backup-enabled">Backup Automático</Label>
                          <p className="text-sm text-muted-foreground">Habilitar backups programados</p>
                        </div>
                        <Switch
                          id="backup-enabled"
                          checked={backupConfig.enabled}
                          onCheckedChange={(checked: boolean) =>
                            updateBackupConfigMutation.mutate({ enabled: checked })
                          }
                        />
                      </div>
                      <div className="flex items-center justify-between">
                        <div>
                          <Label htmlFor="compress">Comprimir Backups</Label>
                          <p className="text-sm text-muted-foreground">Usar compresión gzip</p>
                        </div>
                        <Switch
                          id="compress"
                          checked={backupConfig.compress}
                          onCheckedChange={(checked: boolean) =>
                            updateBackupConfigMutation.mutate({ compress: checked })
                          }
                        />
                      </div>
                      <div>
                        <Label>Programación (Cron)</Label>
                        <Input
                          value={cronDraft ?? backupConfig.schedule_cron}
                          onChange={(e) => {
                            setCronDraft(e.target.value);
                            setCronError(null);
                          }}
                          onBlur={() => {
                            if (cronDraft === null || cronDraft === backupConfig.schedule_cron) {
                              setCronDraft(null);
                              return;
                            }
                            updateBackupConfigMutation.mutate(
                              { schedule_cron: cronDraft },
                              {
                                onSuccess: () => setCronDraft(null),
                                onError: (error: any) =>
                                  setCronError(error.response?.data?.detail || "Expresión cron inválida"),
                              }
                            );
                          }}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") e.currentTarget.blur();
                          }}
                          placeholder="0 2 * * *"
                          aria-invalid={cronError ? true : undefined}
                        />
                        {cronError ? (
                          <p className="text-xs text-destructive mt-1">{cronError}</p>
                        ) : (
                          <p className="text-xs text-muted-foreground mt-1">
                            Default: 0 2 * * * (2:00 AM diario). Se guarda al salir del campo.
                          </p>
                        )}
                      </div>
                      <div>
                        <Label>Retención (cantidad)</Label>
                        <Input
                          type="number"
                          value={backupConfig.retention_count}
                          onChange={(e) =>
                            updateBackupConfigMutation.mutate({
                              retention_count: parseInt(e.target.value) || 7
                            })
                          }
                          min={1}
                          max={100}
                        />
                        <p className="text-xs text-muted-foreground mt-1">
                          Número de backups a mantener
                        </p>
                      </div>
                    </div>
                  )}
                </CardContent>
              </Card>

              {/* Backup History */}
              <Card>
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <div>
                      <CardTitle className="flex items-center gap-2">
                        <Clock className="h-5 w-5" />
                        Historial de Backups
                      </CardTitle>
                      <CardDescription>
                        {backupList?.total || 0} backups registrados
                      </CardDescription>
                    </div>
                    <Button
                      onClick={() => createBackupMutation.mutate()}
                      disabled={createBackupMutation.isPending}
                    >
                      {createBackupMutation.isPending ? (
                        <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                      ) : (
                        <Download className="h-4 w-4 mr-2" />
                      )}
                      Crear Backup
                    </Button>
                  </div>
                </CardHeader>
                <CardContent>
                  {backupsLoading ? (
                    <div className="text-center text-muted-foreground py-8">
                      Cargando backups...
                    </div>
                  ) : (
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Archivo</TableHead>
                          <TableHead>Tipo</TableHead>
                          <TableHead>Tamaño</TableHead>
                          <TableHead>Estado</TableHead>
                          <TableHead>Creado por</TableHead>
                          <TableHead>Fecha</TableHead>
                          <TableHead>Acciones</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {!backupList?.backups || backupList.backups.length === 0 ? (
                          <TableRow>
                            <TableCell colSpan={7} className="text-center text-muted-foreground py-8">
                              No hay backups registrados
                            </TableCell>
                          </TableRow>
                        ) : (
                          backupList.backups.map((backup) => (
                            <TableRow key={backup.id}>
                              <TableCell className="font-mono text-sm max-w-[200px] truncate">
                                {backup.filename}
                              </TableCell>
                              <TableCell>
                                <Badge variant={backup.backup_type === "scheduled" ? "secondary" : "outline"}>
                                  {backup.backup_type === "scheduled" ? "Programado" : "Manual"}
                                </Badge>
                              </TableCell>
                              <TableCell>
                                {backup.file_size_human || "-"}
                              </TableCell>
                              <TableCell>
                                <Badge variant={backup.status === "completed" ? "default" : "destructive"}>
                                  {backup.status === "completed" ? "Completado" : "Fallido"}
                                </Badge>
                              </TableCell>
                              <TableCell>
                                {backup.created_by_name || "Sistema"}
                              </TableCell>
                              <TableCell>
                                {format(new Date(backup.created_at), "dd/MM/yyyy HH:mm")}
                              </TableCell>
                              <TableCell>
                                <div className="flex items-center gap-2">
                                  {backup.status === "completed" && (
                                    <Button
                                      variant="outline"
                                      size="sm"
                                      onClick={() => handleDownloadBackup(backup.id, backup.filename)}
                                    >
                                      <Download className="h-4 w-4" />
                                    </Button>
                                  )}
                                  <Button
                                    variant="outline"
                                    size="sm"
                                    onClick={() => {
                                      if (confirm("¿Eliminar este backup?")) {
                                        deleteBackupMutation.mutate(backup.id);
                                      }
                                    }}
                                    disabled={deleteBackupMutation.isPending}
                                  >
                                    <Trash2 className="h-4 w-4" />
                                  </Button>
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
            </div>
          </TabsContent>

          <TabsContent value="appearance">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Palette className="h-5 w-5" />
                  Apariencia
                </CardTitle>
                <CardDescription>
                  Personaliza la apariencia de la interfaz
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                {/* Navigation Layout */}
                <div>
                  <Label className="text-base font-medium">Tipo de navegación</Label>
                  <p className="text-sm text-muted-foreground mb-4">
                    Elige entre barra de navegación superior o barra lateral
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <button
                      onClick={() => setNavLayout("top")}
                      className={cn(
                        "border-2 rounded-lg p-4 text-left transition-colors",
                        navLayout === "top"
                          ? "border-primary bg-primary/5"
                          : "border-muted hover:border-muted-foreground/30"
                      )}
                    >
                      <div className="flex items-center gap-3 mb-3">
                        <PanelTop className="h-5 w-5" />
                        <span className="font-medium">Barra superior</span>
                      </div>
                      {/* Preview */}
                      <div className="border rounded bg-muted/50 p-2 space-y-1">
                        <div className="h-3 bg-foreground/20 rounded w-full" />
                        <div className="h-16 bg-background rounded" />
                      </div>
                      <p className="text-xs text-muted-foreground mt-2">
                        Navegación horizontal clásica en la parte superior
                      </p>
                    </button>
                    <button
                      onClick={() => setNavLayout("sidebar")}
                      className={cn(
                        "border-2 rounded-lg p-4 text-left transition-colors",
                        navLayout === "sidebar"
                          ? "border-primary bg-primary/5"
                          : "border-muted hover:border-muted-foreground/30"
                      )}
                    >
                      <div className="flex items-center gap-3 mb-3">
                        <PanelLeft className="h-5 w-5" />
                        <span className="font-medium">Barra lateral</span>
                      </div>
                      {/* Preview */}
                      <div className="border rounded bg-muted/50 p-2 flex gap-1">
                        <div className="w-6 h-[4.5rem] bg-foreground/20 rounded shrink-0" />
                        <div className="flex-1 h-[4.5rem] bg-background rounded" />
                      </div>
                      <p className="text-xs text-muted-foreground mt-2">
                        Navegación vertical colapsable a la izquierda
                      </p>
                    </button>
                  </div>
                </div>

                {/* Theme */}
                <div className="border-t pt-6">
                  <Label className="text-base font-medium">Tema</Label>
                  <p className="text-sm text-muted-foreground mb-4">
                    Elige entre modo claro u oscuro
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <button
                      onClick={() => setTheme("light")}
                      className={cn(
                        "border-2 rounded-lg p-4 text-left transition-colors",
                        theme === "light"
                          ? "border-primary bg-primary/5"
                          : "border-muted hover:border-muted-foreground/30"
                      )}
                    >
                      <div className="flex items-center gap-3 mb-3">
                        <Sun className="h-5 w-5" />
                        <span className="font-medium">Claro</span>
                      </div>
                      <div className="border rounded p-2 bg-white">
                        <div className="h-2 bg-gray-200 rounded w-full mb-1" />
                        <div className="h-2 bg-gray-100 rounded w-3/4 mb-1" />
                        <div className="h-2 bg-gray-200 rounded w-1/2" />
                      </div>
                    </button>
                    <button
                      onClick={() => setTheme("dark")}
                      className={cn(
                        "border-2 rounded-lg p-4 text-left transition-colors",
                        theme === "dark"
                          ? "border-primary bg-primary/5"
                          : "border-muted hover:border-muted-foreground/30"
                      )}
                    >
                      <div className="flex items-center gap-3 mb-3">
                        <Moon className="h-5 w-5" />
                        <span className="font-medium">Oscuro</span>
                      </div>
                      <div className="border rounded p-2 bg-gray-900">
                        <div className="h-2 bg-gray-700 rounded w-full mb-1" />
                        <div className="h-2 bg-gray-800 rounded w-3/4 mb-1" />
                        <div className="h-2 bg-gray-700 rounded w-1/2" />
                      </div>
                    </button>
                  </div>
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="contact">
            <Card>
              <CardHeader>
                <CardTitle>{t("config.contactTitle")}</CardTitle>
                <CardDescription>{t("config.contactDesc")}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="flex items-start gap-4 p-4 rounded-lg border bg-muted/40">
                  <div className="h-12 w-12 rounded-full bg-primary/10 flex items-center justify-center flex-shrink-0">
                    <span className="text-lg font-semibold text-primary">BS</span>
                  </div>
                  <div className="space-y-1">
                    <p className="font-semibold text-base">Brian Schmidt</p>
                    <p className="text-sm text-muted-foreground">{t("config.contactRole")}</p>
                  </div>
                </div>

                <div className="space-y-3">
                  <a
                    href="mailto:brians444@gmail.com"
                    className="flex items-center gap-3 p-3 rounded-lg border hover:bg-muted/50 transition-colors group"
                  >
                    <Mail className="h-5 w-5 text-muted-foreground group-hover:text-primary transition-colors" />
                    <div>
                      <p className="text-xs text-muted-foreground">{t("config.contactEmail")}</p>
                      <p className="text-sm font-medium">brians444@gmail.com</p>
                    </div>
                    <ExternalLink className="h-4 w-4 text-muted-foreground ml-auto opacity-0 group-hover:opacity-100 transition-opacity" />
                  </a>
                </div>

                <p className="text-xs text-muted-foreground pt-2 border-t">
                  {t("config.contactFooter")}
                </p>
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>
      </div>
    </div>
  );
}