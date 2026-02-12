"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { deviceService, subnetService, assetTypeService, networkLevelService, locationService, sectorService, instalacionService, authService } from "@/lib/services";
import { Device, DeviceCreate, DeviceUpdate, DeviceInterface, DeviceInterfaceCreate, Subnet, AssetType, NetworkLevel, Location as LocationType, Sector, Instalacion, FreeIP, DevicePingResult } from "@/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { TableStyleSelector, tableStyles, useTableStyle } from "@/components/ui/table-style-selector";
import { Plus, Eye, Trash2, Key, Edit, Wifi, WifiOff, Loader2, Network, Star, MessageSquare, History } from "lucide-react";
import { DeviceNotes } from "@/components/device-notes";
import { DeviceHistoryTimeline } from "@/components/device-history-timeline";
import { useTranslation } from "@/i18n/i18n-provider";

export default function DevicesPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [showEditModal, setShowEditModal] = useState(false);
  const [selectedDevice, setSelectedDevice] = useState<Device | null>(null);
  const [showCredentials, setShowCredentials] = useState<number | null>(null);
  const [showAddCredential, setShowAddCredential] = useState(false);
  const [newCredential, setNewCredential] = useState({ username: "", password: "", description: "" });

  // Estado para interfaces de red
  const [showInterfaces, setShowInterfaces] = useState<Device | null>(null);
  const [showAddInterface, setShowAddInterface] = useState(false);
  const [editingInterface, setEditingInterface] = useState<DeviceInterface | null>(null);

  // Estado para notas e historial
  const [showNotesDevice, setShowNotesDevice] = useState<Device | null>(null);
  const [showHistoryDevice, setShowHistoryDevice] = useState<Device | null>(null);
  const [currentUser, setCurrentUser] = useState<{ id: number; is_admin: boolean } | null>(null);

  // Estado para ping
  const [pingResults, setPingResults] = useState<Record<number, DevicePingResult>>({});
  const [pingLoading, setPingLoading] = useState<Record<number, boolean>>({});

  // Estado para estilo de tabla
  const { tableStyle, setTableStyle } = useTableStyle();

  // Estados para filtros
  const [filters, setFilters] = useState({
    name: "",
    hostname: "",
    ip_address: "",
    mac_address: "",
    network_level: "",
    subnet_id: "",
    location_id: "",
    sector_id: "",
    instalacion_id: "",
    asset_type: "",
    brand: "",
  });
  const [showFilters, setShowFilters] = useState(false);

  const { data: devices, isLoading }: { data: Device[] | undefined; isLoading: boolean } = useQuery({
    queryKey: ["devices"],
    queryFn: () => deviceService.getDevices(),
  });

  // Filtrar dispositivos basado en los filtros activos
  const filteredDevices = devices?.filter(device => {
    // Check if any interface matches the IP/MAC filter
    const matchesIp = !filters.ip_address || device.interfaces?.some(i => i.ip_address && i.ip_address.includes(filters.ip_address));
    const matchesMac = !filters.mac_address || device.interfaces?.some(i => i.mac_address && i.mac_address.toLowerCase().includes(filters.mac_address.toLowerCase()));
    const matchesSubnet = !filters.subnet_id || device.interfaces?.some(i => i.subnet_id?.toString() === filters.subnet_id);

    return (
      (!filters.name || device.name.toLowerCase().includes(filters.name.toLowerCase())) &&
      (!filters.hostname || (device.hostname && device.hostname.toLowerCase().includes(filters.hostname.toLowerCase()))) &&
      matchesIp &&
      matchesMac &&
      (!filters.network_level || device.network_level_name?.toLowerCase() === filters.network_level.toLowerCase()) &&
      matchesSubnet &&
      (!filters.location_id || device.location_id?.toString() === filters.location_id) &&
      (!filters.sector_id || device.sector_id?.toString() === filters.sector_id) &&
      (!filters.instalacion_id || device.instalacion_id?.toString() === filters.instalacion_id) &&
      (!filters.asset_type || device.asset_type?.toString() === filters.asset_type) &&
      (!filters.brand || (device.brand && device.brand.toLowerCase().includes(filters.brand.toLowerCase())))
    );
  });

  const { data: subnets }: { data: Subnet[] | undefined } = useQuery({
    queryKey: ["subnets"],
    queryFn: () => subnetService.getSubnets(),
  });

  const { data: assetTypes }: { data: AssetType[] | undefined } = useQuery({
    queryKey: ["asset-types"],
    queryFn: () => assetTypeService.getAssetTypes(),
  });

  const { data: networkLevels }: { data: NetworkLevel[] | undefined } = useQuery({
    queryKey: ["network-levels"],
    queryFn: () => networkLevelService.getNetworkLevels(),
  });

  const { data: locations }: { data: LocationType[] | undefined } = useQuery({
    queryKey: ["locations"],
    queryFn: () => locationService.getLocations(),
  });

  const { data: sectors }: { data: Sector[] | undefined } = useQuery({
    queryKey: ["sectors"],
    queryFn: () => sectorService.getSectors(),
  });

  const { data: instalaciones }: { data: Instalacion[] | undefined } = useQuery({
    queryKey: ["instalaciones"],
    queryFn: () => instalacionService.getInstalaciones(),
  });

  // Get current user for notes permissions
  const { data: me } = useQuery({
    queryKey: ["me"],
    queryFn: () => authService.getMe(),
    staleTime: 300000,
  });
  if (me && !currentUser) {
    setCurrentUser({ id: me.id, is_admin: me.is_admin });
  }

  const deleteMutation = useMutation({
    mutationFn: (id: number) => deviceService.deleteDevice(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["devices"] });
      queryClient.invalidateQueries({ queryKey: ["subnets"] });
    },
  });

  const credentialMutation = useMutation({
    mutationFn: (credential: { username: string; password: string; description?: string }) => {
      const cleanedCredential = {
        username: credential.username,
        password: credential.password,
        ...(credential.description && credential.description.trim() && { description: credential.description })
      };
      return deviceService.addCredential(showCredentials!, cleanedCredential);
    },
    onSuccess: () => {
      setShowAddCredential(false);
      setNewCredential({ username: "", password: "", description: "" });
      queryClient.invalidateQueries({ queryKey: ["devices"] });
    },
  });

  const deleteCredentialMutation = useMutation({
    mutationFn: (credentialId: number) => deviceService.deleteCredential(credentialId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["devices"] });
    },
  });

  const handleCreateDevice = () => {
    setSelectedDevice(null);
    setShowCreateModal(true);
  };

  const handleEditDevice = (device: Device) => {
    setSelectedDevice({
      ...device,
      location_id: device.location_id || null,
      sector_id: device.sector_id || null,
      instalacion_id: device.instalacion_id || null,
    });
    setShowEditModal(true);
  };

  const handleViewCredentials = (deviceId: number) => {
    setShowCredentials(showCredentials === deviceId ? null : deviceId);
  };

  const handleDelete = (id: number) => {
    if (confirm(t("devices.confirmDelete"))) {
      deleteMutation.mutate(id);
    }
  };

  const handleAddCredential = (e: React.FormEvent) => {
    e.preventDefault();
    credentialMutation.mutate(newCredential);
  };

  const handleDeleteCredential = (credentialId: number) => {
    if (confirm(t("devices.confirmDeleteCredential"))) {
      deleteCredentialMutation.mutate(credentialId);
    }
  };

  const handlePing = async (device: Device) => {
    setPingLoading(prev => ({ ...prev, [device.id]: true }));
    try {
      const result = await deviceService.pingDevice(device.id);
      setPingResults(prev => ({ ...prev, [device.id]: result }));
    } catch {
      setPingResults(prev => ({
        ...prev,
        [device.id]: {
          device_id: device.id,
          device_name: device.name,
          ip_address: device.primary_ip || "",
          online: false,
          latency_ms: null,
          error: t("common.error")
        }
      }));
    } finally {
      setPingLoading(prev => ({ ...prev, [device.id]: false }));
    }
  };

  const handleFilterChange = (key: keyof typeof filters, value: string) => {
    setFilters(prev => ({ ...prev, [key]: value }));
  };

  const clearFilters = () => {
    setFilters({
      name: "",
      hostname: "",
      ip_address: "",
      mac_address: "",
      network_level: "",
      subnet_id: "",
      location_id: "",
      sector_id: "",
      instalacion_id: "",
      asset_type: "",
      brand: "",
    });
  };

  const hasActiveFilters = Object.values(filters).some(value => value !== "");

  if (isLoading) {
    return <div className="min-h-screen flex items-center justify-center">{t("common.loading")}</div>;
  }

  return (
    <div className="min-h-screen bg-background">
      <div className="container mx-auto p-6">
        <div className="flex justify-between items-center mb-6">
          <h1 className="text-3xl font-bold">{t("devices.title")}</h1>
          <div className="flex gap-2">
            <TableStyleSelector value={tableStyle} onChange={setTableStyle} />
            <Button variant="outline" onClick={() => setShowFilters(!showFilters)}>
              <svg className="h-4 w-4 mr-2" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 4a1 1 0 011-1h16a1 1 0 011 1v2.586a1 1 0 01-.293.707l-6.414 6.414a1 1 0 00-.293.707V17l-4 4v-6.586a1 1 0 00-.293-.707L3.293 7.293A1 1 0 013 6.586V4z" />
              </svg>
              {t("common.filter")} {hasActiveFilters && <span className="ml-1 bg-primary text-primary-foreground rounded-full px-2 py-0.5 text-xs">{Object.values(filters).filter(v => v !== "").length}</span>}
            </Button>
            <Button onClick={handleCreateDevice}>
              <Plus className="mr-2 h-4 w-4" /> {t("devices.addDevice")}
            </Button>
          </div>
        </div>

        {/* Panel de Filtros */}
        {showFilters && (
          <Card className="mb-6">
            <CardContent className="pt-6">
              <div className="flex justify-between items-center mb-4">
                <h3 className="text-lg font-semibold">Filtros</h3>
                <Button variant="outline" size="sm" onClick={clearFilters}>
                  Limpiar filtros
                </Button>
              </div>
              <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
                <div>
                  <label className="text-sm font-medium mb-1 block">Nombre</label>
                  <Input
                    placeholder="Buscar por nombre"
                    value={filters.name}
                    onChange={(e) => handleFilterChange("name", e.target.value)}
                  />
                </div>
                <div>
                  <label className="text-sm font-medium mb-1 block">Hostname</label>
                  <Input
                    placeholder="Buscar por hostname"
                    value={filters.hostname}
                    onChange={(e) => handleFilterChange("hostname", e.target.value)}
                  />
                </div>
                <div>
                  <label className="text-sm font-medium mb-1 block">Dirección IP</label>
                  <Input
                    placeholder="Buscar por IP"
                    value={filters.ip_address}
                    onChange={(e) => handleFilterChange("ip_address", e.target.value)}
                  />
                </div>
                <div>
                  <label className="text-sm font-medium mb-1 block">MAC Address</label>
                  <Input
                    placeholder="Buscar por MAC"
                    value={filters.mac_address}
                    onChange={(e) => handleFilterChange("mac_address", e.target.value)}
                  />
                </div>
                <div>
                  <label className="text-sm font-medium mb-1 block">Ubicación</label>
                  <Select
                    value={filters.location_id}
                    onValueChange={(value) => {
                      setFilters(prev => ({
                        ...prev,
                        location_id: value,
                        sector_id: "",
                        instalacion_id: ""
                      }));
                    }}
                  >
                    <SelectTrigger>
                      <SelectValue placeholder="Seleccionar ubicación" />
                    </SelectTrigger>
                    <SelectContent>
                      {locations?.map((location) => (
                        <SelectItem key={location.id} value={location.id.toString()}>
                          {location.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="text-sm font-medium mb-1 block">Locación</label>
                  <Select
                    value={filters.sector_id}
                    onValueChange={(value) => {
                      setFilters(prev => ({
                        ...prev,
                        sector_id: value,
                        instalacion_id: ""
                      }));
                    }}
                    disabled={!filters.location_id}
                  >
                    <SelectTrigger>
                      <SelectValue placeholder={filters.location_id ? "Seleccionar locación" : "Primero seleccione ubicación"} />
                    </SelectTrigger>
                    <SelectContent>
                      {sectors?.filter(s => s.location_id.toString() === filters.location_id).map((sector) => (
                        <SelectItem key={sector.id} value={sector.id.toString()}>
                          {sector.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="text-sm font-medium mb-1 block">Instalación</label>
                  <Select
                    value={filters.instalacion_id}
                    onValueChange={(value) => handleFilterChange("instalacion_id", value)}
                    disabled={!filters.sector_id}
                  >
                    <SelectTrigger>
                      <SelectValue placeholder={filters.sector_id ? "Seleccionar instalación" : "Primero seleccione locación"} />
                    </SelectTrigger>
                    <SelectContent>
                      {instalaciones?.filter(i => i.locacion_id.toString() === filters.sector_id).map((inst) => (
                        <SelectItem key={inst.id} value={inst.id.toString()}>
                          {inst.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="text-sm font-medium mb-1 block">Subred</label>
                  <Select value={filters.subnet_id} onValueChange={(value) => handleFilterChange("subnet_id", value)}>
                    <SelectTrigger>
                      <SelectValue placeholder="Seleccionar subred" />
                    </SelectTrigger>
                    <SelectContent>
                      {subnets?.map((subnet) => (
                        <SelectItem key={subnet.id} value={subnet.id.toString()}>
                          {subnet.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="text-sm font-medium mb-1 block">Nivel de Red</label>
                  <Select value={filters.network_level} onValueChange={(value) => handleFilterChange("network_level", value)}>
                    <SelectTrigger>
                      <SelectValue placeholder="Seleccionar nivel" />
                    </SelectTrigger>
                    <SelectContent>
                      {networkLevels?.map((level) => (
                        <SelectItem key={level.id} value={level.name}>
                          {level.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="text-sm font-medium mb-1 block">Tipo de Activo</label>
                  <Select value={filters.asset_type} onValueChange={(value) => handleFilterChange("asset_type", value)}>
                    <SelectTrigger>
                      <SelectValue placeholder="Seleccionar tipo" />
                    </SelectTrigger>
                    <SelectContent>
                      {assetTypes?.map((type) => (
                        <SelectItem key={type.id} value={type.id.toString()}>
                          {type.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="text-sm font-medium mb-1 block">Marca</label>
                  <Input
                    placeholder="Buscar por marca"
                    value={filters.brand}
                    onChange={(e) => handleFilterChange("brand", e.target.value)}
                  />
                </div>
              </div>
            </CardContent>
          </Card>
        )}

        <div className="border rounded-md overflow-hidden">
          <Table className={tableStyles[tableStyle].tableClass}>
            <TableHeader>
              <TableRow>
                <TableHead className={tableStyles[tableStyle].cellClass}>Nombre</TableHead>
                <TableHead className={tableStyles[tableStyle].cellClass}>Hostname</TableHead>
                <TableHead className={tableStyles[tableStyle].cellClass}>Estado</TableHead>
                <TableHead className={tableStyles[tableStyle].cellClass}>Tipo</TableHead>
                <TableHead className={tableStyles[tableStyle].cellClass}>Nivel</TableHead>
                <TableHead className={tableStyles[tableStyle].cellClass}>Subred</TableHead>
                <TableHead className={tableStyles[tableStyle].cellClass}>Ubicación</TableHead>
                <TableHead className={tableStyles[tableStyle].cellClass}>Locación</TableHead>
                <TableHead className={tableStyles[tableStyle].cellClass}>Instalación</TableHead>
                <TableHead className={tableStyles[tableStyle].cellClass}>IP Primaria</TableHead>
                <TableHead className={tableStyles[tableStyle].cellClass}>MAC</TableHead>
                <TableHead className={`text-right ${tableStyles[tableStyle].cellClass}`}>Acciones</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filteredDevices?.map((device) => (
                <TableRow key={device.id} className={tableStyles[tableStyle].rowClass}>
                  <TableCell className={`font-medium ${tableStyles[tableStyle].cellClass}`}>{device.name}</TableCell>
                  <TableCell className={tableStyles[tableStyle].cellClass}>{device.hostname || "-"}</TableCell>
                  <TableCell className={tableStyles[tableStyle].cellClass}>
                    {pingLoading[device.id] ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : pingResults[device.id] ? (
                      pingResults[device.id].online ? (
                        <Badge className="bg-green-500/15 text-green-700 border-green-300 cursor-pointer" variant="outline" onClick={() => handlePing(device)}>
                          <Wifi className="h-3 w-3 mr-1" />
                          {pingResults[device.id].latency_ms !== null ? `${pingResults[device.id].latency_ms}ms` : "Online"}
                        </Badge>
                      ) : (
                        <Badge variant="secondary" className="cursor-pointer" onClick={() => handlePing(device)}>
                          <WifiOff className="h-3 w-3 mr-1" />
                          Offline
                        </Badge>
                      )
                    ) : (
                      <Button size="sm" variant="ghost" className="h-6 px-2 text-xs" onClick={() => handlePing(device)}>
                        <Wifi className="h-3 w-3 mr-1" />
                        Ping
                      </Button>
                    )}
                  </TableCell>
                  <TableCell className={tableStyles[tableStyle].cellClass}>{device.asset_type_name || "-"}</TableCell>
                  <TableCell className={tableStyles[tableStyle].cellClass}>{device.network_level_name || "-"}</TableCell>
                  <TableCell className={tableStyles[tableStyle].cellClass}>{device.primary_subnet_name || "-"}</TableCell>
                  <TableCell className={tableStyles[tableStyle].cellClass}>{device.location_name || "-"}</TableCell>
                  <TableCell className={tableStyles[tableStyle].cellClass}>{device.sector_name || "-"}</TableCell>
                  <TableCell className={tableStyles[tableStyle].cellClass}>{device.instalacion_name || "-"}</TableCell>
                  <TableCell className={`font-mono ${tableStyle === "compact" ? "text-xs" : "text-sm"} ${tableStyles[tableStyle].cellClass}`}>
                    {device.primary_ip || "-"}
                    {device.interfaces?.length > 1 && <span className="text-muted-foreground ml-1">(+{device.interfaces.length - 1})</span>}
                  </TableCell>
                  <TableCell className={tableStyles[tableStyle].cellClass}>{device.primary_mac || "-"}</TableCell>
                  <TableCell className={`text-right ${tableStyles[tableStyle].cellClass}`}>
                    <div className="flex gap-1 justify-end">
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 w-7 p-0"
                        onClick={() => setShowNotesDevice(device)}
                        title="Notas"
                      >
                        <MessageSquare className="h-3 w-3" />
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 w-7 p-0"
                        onClick={() => setShowHistoryDevice(device)}
                        title="Historial"
                      >
                        <History className="h-3 w-3" />
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 w-7 p-0"
                        onClick={() => setShowInterfaces(device)}
                        title="Interfaces de red"
                      >
                        <Network className="h-3 w-3" />
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 w-7 p-0"
                        onClick={() => handleViewCredentials(device.id)}
                        title="Credenciales"
                      >
                        <Key className="h-3 w-3" />
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 w-7 p-0"
                        onClick={() => handleEditDevice(device)}
                        title="Editar"
                      >
                        <Edit className="h-3 w-3" />
                      </Button>
                      <Button
                        size="sm"
                        variant="destructive"
                        className="h-7 w-7 p-0"
                        onClick={() => handleDelete(device.id)}
                        title="Eliminar"
                      >
                        <Trash2 className="h-3 w-3" />
                      </Button>
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>

        {showCredentials !== null && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-2xl w-full max-h-[90vh] overflow-y-auto">
              <div className="flex justify-between items-center mb-4">
                <h2 className="text-xl font-bold">Credenciales</h2>
                <Button onClick={() => setShowAddCredential(true)}>
                  <Plus className="h-4 w-4 mr-2" /> Agregar Credencial
                </Button>
              </div>
              {devices?.find(d => d.id === showCredentials)?.credentials.length === 0 ? (
                <p className="text-muted-foreground">No hay credenciales</p>
              ) : (
                <div className="space-y-2">
                  {devices?.find(d => d.id === showCredentials)?.credentials.map((cred) => (
                    <div key={cred.id} className="p-3 border rounded">
                      <div className="flex justify-between items-start">
                        <div>
                          <div><strong>Usuario:</strong> {cred.username}</div>
                          <div><strong>Descripción:</strong> {cred.description || "-"}</div>
                        </div>
                        <Button
                          size="sm"
                          variant="destructive"
                          onClick={() => handleDeleteCredential(cred.id)}
                        >
                          <Trash2 className="h-3 w-3" />
                        </Button>
                      </div>
                      <Button
                        size="sm"
                        className="mt-2"
                        onClick={async () => {
                          const data = await deviceService.getCredential(cred.id);
                          alert(`Contraseña: ${data.password}`);
                        }}
                      >
                        <Eye className="h-3 w-3 mr-2" /> Mostrar
                      </Button>
                    </div>
                  ))}
                </div>
              )}
              <Button variant="outline" className="mt-4" onClick={() => setShowCredentials(null)}>
                Cerrar
              </Button>
            </div>
          </div>
        )}

        {showAddCredential && showCredentials !== null && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">Nueva Credencial</h2>
              <form onSubmit={handleAddCredential} className="space-y-4">
                <div>
                  <label className="text-sm font-medium">Usuario *</label>
                  <Input
                    value={newCredential.username}
                    onChange={(e) => setNewCredential({ ...newCredential, username: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Contraseña *</label>
                  <Input
                    type="password"
                    value={newCredential.password}
                    onChange={(e) => setNewCredential({ ...newCredential, password: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Descripción</label>
                  <Input
                    value={newCredential.description || ""}
                    onChange={(e) => setNewCredential({ ...newCredential, description: e.target.value })}
                  />
                </div>
                <div className="flex gap-2 justify-end">
                  <Button type="button" variant="outline" onClick={() => setShowAddCredential(false)}>
                    Cancelar
                  </Button>
                  <Button type="submit" disabled={credentialMutation.isPending}>
                    {credentialMutation.isPending ? "Guardando..." : "Guardar"}
                  </Button>
                </div>
              </form>
            </div>
          </div>
        )}

        {showCreateModal && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-2xl w-full max-h-[90vh] overflow-y-auto">
              <h2 className="text-xl font-bold mb-4">Nuevo Dispositivo</h2>
              <CreateDeviceForm
                assetTypes={assetTypes || []}
                networkLevels={networkLevels || []}
                locations={locations || []}
                sectors={sectors || []}
                instalaciones={instalaciones || []}
                onSuccess={() => {
                  setShowCreateModal(false);
                  queryClient.invalidateQueries({ queryKey: ["devices"] });
                }}
                onCancel={() => setShowCreateModal(false)}
              />
            </div>
          </div>
        )}

        {showEditModal && selectedDevice && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-2xl w-full max-h-[90vh] overflow-y-auto">
              <h2 className="text-xl font-bold mb-4">Editar Dispositivo</h2>
              <EditDeviceForm
                device={selectedDevice}
                assetTypes={assetTypes || []}
                networkLevels={networkLevels || []}
                locations={locations || []}
                sectors={sectors || []}
                instalaciones={instalaciones || []}
                onSuccess={() => {
                  setShowEditModal(false);
                  setSelectedDevice(null);
                  queryClient.invalidateQueries({ queryKey: ["devices"] });
                }}
                onCancel={() => {
                  setShowEditModal(false);
                  setSelectedDevice(null);
                }}
              />
            </div>
          </div>
        )}

        {/* Modal de Interfaces de Red */}
        {showInterfaces && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-4xl w-full max-h-[90vh] overflow-y-auto">
              <div className="flex justify-between items-center mb-4">
                <div>
                  <h2 className="text-xl font-bold">Interfaces de Red</h2>
                  <p className="text-sm text-muted-foreground">{showInterfaces.name}</p>
                </div>
                <div className="flex gap-2">
                  <Button onClick={() => { setEditingInterface(null); setShowAddInterface(true); }}>
                    <Plus className="h-4 w-4 mr-2" /> Agregar Interfaz
                  </Button>
                  <Button variant="outline" onClick={() => { setShowInterfaces(null); setShowAddInterface(false); setEditingInterface(null); }}>
                    Cerrar
                  </Button>
                </div>
              </div>

              {showInterfaces.interfaces?.length === 0 ? (
                <p className="text-muted-foreground text-center py-8">No hay interfaces configuradas</p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Nombre</TableHead>
                      <TableHead>IP</TableHead>
                      <TableHead>MAC</TableHead>
                      <TableHead>Subred</TableHead>
                      <TableHead>Gateway</TableHead>
                      <TableHead>Primaria</TableHead>
                      <TableHead className="text-right">Acciones</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {showInterfaces.interfaces?.map((iface) => (
                      <TableRow key={iface.id}>
                        <TableCell className="font-medium">{iface.name}</TableCell>
                        <TableCell className="font-mono">{iface.ip_address || "-"}</TableCell>
                        <TableCell className="font-mono text-xs">{iface.mac_address || "-"}</TableCell>
                        <TableCell>{iface.subnet_name || "-"}</TableCell>
                        <TableCell className="font-mono">{iface.default_gateway || "-"}</TableCell>
                        <TableCell>
                          {iface.is_primary ? (
                            <Badge className="bg-yellow-500/15 text-yellow-700 border-yellow-300">
                              <Star className="h-3 w-3 mr-1 fill-current" /> Primaria
                            </Badge>
                          ) : (
                            <Button
                              size="sm"
                              variant="ghost"
                              className="h-6 text-xs"
                              onClick={async () => {
                                await deviceService.setInterfacePrimary(showInterfaces.id, iface.id);
                                queryClient.invalidateQueries({ queryKey: ["devices"] });
                                const updated = await deviceService.getDevice(showInterfaces.id);
                                setShowInterfaces(updated);
                              }}
                            >
                              Hacer primaria
                            </Button>
                          )}
                        </TableCell>
                        <TableCell className="text-right">
                          <div className="flex gap-1 justify-end">
                            <Button
                              size="sm"
                              variant="outline"
                              className="h-7 w-7 p-0"
                              onClick={() => { setEditingInterface(iface); setShowAddInterface(true); }}
                            >
                              <Edit className="h-3 w-3" />
                            </Button>
                            <Button
                              size="sm"
                              variant="destructive"
                              className="h-7 w-7 p-0"
                              onClick={async () => {
                                if (confirm("¿Eliminar esta interfaz?")) {
                                  await deviceService.deleteInterface(showInterfaces.id, iface.id);
                                  queryClient.invalidateQueries({ queryKey: ["devices"] });
                                  const updated = await deviceService.getDevice(showInterfaces.id);
                                  setShowInterfaces(updated);
                                }
                              }}
                            >
                              <Trash2 className="h-3 w-3" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </div>
          </div>
        )}

        {/* Modal Agregar/Editar Interfaz */}
        {showAddInterface && showInterfaces && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-[60]">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-lg w-full">
              <h3 className="text-lg font-bold mb-4">
                {editingInterface ? "Editar Interfaz" : "Nueva Interfaz"}
              </h3>
              <InterfaceForm
                deviceId={showInterfaces.id}
                existingInterface={editingInterface}
                subnets={subnets || []}
                onSuccess={async () => {
                  setShowAddInterface(false);
                  setEditingInterface(null);
                  queryClient.invalidateQueries({ queryKey: ["devices"] });
                  const updated = await deviceService.getDevice(showInterfaces.id);
                  setShowInterfaces(updated);
                }}
                onCancel={() => { setShowAddInterface(false); setEditingInterface(null); }}
              />
            </div>
          </div>
        )}

        {/* Modal de Notas */}
        {showNotesDevice && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-2xl w-full max-h-[90vh] overflow-y-auto">
              <div className="flex justify-between items-center mb-4">
                <div>
                  <h2 className="text-xl font-bold">Notas</h2>
                  <p className="text-sm text-muted-foreground">{showNotesDevice.name}</p>
                </div>
                <Button variant="outline" onClick={() => setShowNotesDevice(null)}>
                  Cerrar
                </Button>
              </div>
              <DeviceNotes
                deviceId={showNotesDevice.id}
                currentUserId={currentUser?.id || 0}
                isAdmin={currentUser?.is_admin || false}
              />
            </div>
          </div>
        )}

        {/* Modal de Historial */}
        {showHistoryDevice && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-3xl w-full max-h-[90vh] overflow-y-auto">
              <div className="flex justify-between items-center mb-4">
                <div>
                  <h2 className="text-xl font-bold">Historial de Cambios</h2>
                  <p className="text-sm text-muted-foreground">{showHistoryDevice.name}</p>
                </div>
                <Button variant="outline" onClick={() => setShowHistoryDevice(null)}>
                  Cerrar
                </Button>
              </div>
              <DeviceHistoryTimeline deviceId={showHistoryDevice.id} />
            </div>
          </div>
        )}

        {filteredDevices?.length === 0 && (
          <div className="text-center py-12">
            {hasActiveFilters ? (
              <div>
                <p className="text-muted-foreground">No se encontraron dispositivos con los filtros aplicados.</p>
                <Button variant="outline" className="mt-2" onClick={clearFilters}>
                  Limpiar filtros
                </Button>
              </div>
            ) : (
              <p className="text-muted-foreground">No hay dispositivos registrados.</p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function CreateDeviceForm({ onSuccess, onCancel, assetTypes, networkLevels, locations, sectors, instalaciones }: { onSuccess: () => void; onCancel: () => void; assetTypes: AssetType[]; networkLevels: NetworkLevel[]; locations: LocationType[]; sectors: Sector[]; instalaciones: Instalacion[] }) {
  const [formData, setFormData] = useState({
    name: "",
    hostname: "",
    location_id: null as number | null,
    sector_id: null as number | null,
    instalacion_id: null as number | null,
    detail: "",
    model: null as string | null,
    brand: null as string | null,
    asset_type: null as number | null,
    network_level: null as number | null,
  });

  const mutation = useMutation({
    mutationFn: () => {
      const cleanedData = Object.fromEntries(
        Object.entries(formData).filter(([_, value]) =>
          value !== "" && value !== null && value !== undefined
        )
      );
      return deviceService.createDevice(cleanedData as unknown as DeviceCreate);
    },
    onSuccess: () => {
      onSuccess();
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    mutation.mutate();
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <p className="text-sm text-muted-foreground mb-4">
        Después de crear el dispositivo, podrás agregar interfaces de red (IP, MAC, etc.) desde la vista de detalles.
      </p>
      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="text-sm font-medium">Nombre *</label>
          <Input
            value={formData.name}
            onChange={(e) => setFormData({ ...formData, name: e.target.value })}
            required
          />
        </div>
        <div>
          <label className="text-sm font-medium">Hostname</label>
          <Input
            placeholder="server01"
            value={formData.hostname}
            onChange={(e) => setFormData({ ...formData, hostname: e.target.value })}
          />
        </div>
        <div>
          <label className="text-sm font-medium">Ubicación</label>
          <Select
            value={formData.location_id?.toString() || ""}
            onValueChange={(value) => {
              const locationId = value ? parseInt(value) : null;
              setFormData({
                ...formData,
                location_id: locationId,
                sector_id: null,
                instalacion_id: null,
              });
            }}
          >
            <SelectTrigger>
              <SelectValue placeholder="Seleccionar ubicación" />
            </SelectTrigger>
            <SelectContent>
              {locations.map((location) => (
                <SelectItem key={location.id} value={location.id.toString()}>
                  {location.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <label className="text-sm font-medium">Locación</label>
          <Select
            value={formData.sector_id?.toString() || ""}
            onValueChange={(value) => {
              const sectorId = value ? parseInt(value) : null;
              setFormData({ ...formData, sector_id: sectorId, instalacion_id: null });
            }}
            disabled={!formData.location_id}
          >
            <SelectTrigger>
              <SelectValue placeholder={formData.location_id ? "Seleccionar locación" : "Seleccione primero una ubicación"} />
            </SelectTrigger>
            <SelectContent>
              {sectors
                .filter(sector => sector.location_id === formData.location_id)
                .map((sector) => (
                  <SelectItem key={sector.id} value={sector.id.toString()}>
                    {sector.name}
                  </SelectItem>
                ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <label className="text-sm font-medium">Instalación</label>
          <Select
            value={formData.instalacion_id?.toString() || ""}
            onValueChange={(value) => {
              setFormData({ ...formData, instalacion_id: value ? parseInt(value) : null });
            }}
            disabled={!formData.sector_id}
          >
            <SelectTrigger>
              <SelectValue placeholder={formData.sector_id ? "Seleccionar instalación" : "Seleccione primero una locación"} />
            </SelectTrigger>
            <SelectContent>
              {instalaciones
                .filter(inst => inst.locacion_id === formData.sector_id)
                .map((inst) => (
                  <SelectItem key={inst.id} value={inst.id.toString()}>
                    {inst.name}
                  </SelectItem>
                ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <label className="text-sm font-medium">Asset Type</label>
          <Select value={formData.asset_type?.toString() || ""} onValueChange={(value) => setFormData({ ...formData, asset_type: value ? parseInt(value) : null })}>
            <SelectTrigger>
              <SelectValue placeholder="Seleccionar tipo" />
            </SelectTrigger>
            <SelectContent>
              {assetTypes.map((type) => (
                <SelectItem key={type.id} value={type.id.toString()}>{type.name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <label className="text-sm font-medium">Nivel de Red</label>
          <Select value={formData.network_level?.toString() || ""} onValueChange={(value) => setFormData({ ...formData, network_level: value ? parseInt(value) : null })}>
            <SelectTrigger>
              <SelectValue placeholder="Seleccionar nivel" />
            </SelectTrigger>
            <SelectContent>
              {networkLevels.map((nl) => (
                <SelectItem key={nl.id} value={nl.id.toString()}>{nl.name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <label className="text-sm font-medium">Model</label>
          <Input
            value={formData.model || ""}
            onChange={(e) => setFormData({ ...formData, model: e.target.value })}
          />
        </div>
        <div>
          <label className="text-sm font-medium">Brand</label>
          <Input
            value={formData.brand || ""}
            onChange={(e) => setFormData({ ...formData, brand: e.target.value })}
          />
        </div>
        <div className="col-span-2">
          <label className="text-sm font-medium">Detalle</label>
          <textarea
            className="flex min-h-[80px] w-full rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            value={formData.detail}
            onChange={(e) => setFormData({ ...formData, detail: e.target.value })}
            placeholder="Detalles adicionales del dispositivo"
          />
        </div>
      </div>

      <div className="flex gap-2 justify-end">
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancelar
        </Button>
        <Button type="submit" disabled={mutation.isPending}>
          {mutation.isPending ? "Creando..." : "Crear Dispositivo"}
        </Button>
      </div>
    </form>
  );
}

function EditDeviceForm({ device, onSuccess, onCancel, assetTypes, networkLevels, locations, sectors, instalaciones }: { device: Device; onSuccess: () => void; onCancel: () => void; assetTypes: AssetType[]; networkLevels: NetworkLevel[]; locations: LocationType[]; sectors: Sector[]; instalaciones: Instalacion[] }) {
  const [formData, setFormData] = useState({
    name: device.name,
    hostname: device.hostname || null,
    model: device.model || null,
    brand: device.brand || null,
    asset_type: device.asset_type || null,
    network_level: device.network_level || null,
    location_id: device.location_id || null,
    sector_id: device.sector_id || null,
    instalacion_id: device.instalacion_id || null,
    detail: device.detail || "",
  });

  const mutation = useMutation({
    mutationFn: () => {
      const cleanedData = Object.fromEntries(
        Object.entries(formData).filter(([_, value]) =>
          value !== "" && value !== null && value !== undefined
        )
      );
      return deviceService.updateDevice(device.id, cleanedData as unknown as DeviceUpdate);
    },
    onSuccess: () => {
      onSuccess();
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    mutation.mutate();
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <p className="text-sm text-muted-foreground mb-4">
        Las interfaces de red (IP, MAC) se gestionan en la sección de Interfaces del dispositivo.
      </p>
      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="text-sm font-medium">Nombre *</label>
          <Input
            value={formData.name}
            onChange={(e) => setFormData({ ...formData, name: e.target.value })}
            required
          />
        </div>
        <div>
          <label className="text-sm font-medium">Hostname</label>
          <Input
            placeholder="server01"
            value={formData.hostname || ""}
            onChange={(e) => setFormData({ ...formData, hostname: e.target.value })}
          />
        </div>
        <div>
          <label className="text-sm font-medium">Ubicación</label>
          <Select
            value={formData.location_id?.toString() || ""}
            onValueChange={(value) => {
              const locationId = value ? parseInt(value) : null;
              setFormData({
                ...formData,
                location_id: locationId,
                sector_id: null,
                instalacion_id: null,
              });
            }}
          >
            <SelectTrigger>
              <SelectValue placeholder="Seleccionar ubicación" />
            </SelectTrigger>
            <SelectContent>
              {locations.map((location) => (
                <SelectItem key={location.id} value={location.id.toString()}>
                  {location.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <label className="text-sm font-medium">Locación</label>
          <Select
            value={formData.sector_id?.toString() || ""}
            onValueChange={(value) => {
              const sectorId = value ? parseInt(value) : null;
              setFormData({ ...formData, sector_id: sectorId, instalacion_id: null });
            }}
            disabled={!formData.location_id}
          >
            <SelectTrigger>
              <SelectValue placeholder={formData.location_id ? "Seleccionar locación" : "Seleccione primero una ubicación"} />
            </SelectTrigger>
            <SelectContent>
              {sectors
                .filter(sector => sector.location_id === formData.location_id)
                .map((sector) => (
                  <SelectItem key={sector.id} value={sector.id.toString()}>
                    {sector.name}
                  </SelectItem>
                ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <label className="text-sm font-medium">Instalación</label>
          <Select
            value={formData.instalacion_id?.toString() || ""}
            onValueChange={(value) => {
              setFormData({ ...formData, instalacion_id: value ? parseInt(value) : null });
            }}
            disabled={!formData.sector_id}
          >
            <SelectTrigger>
              <SelectValue placeholder={formData.sector_id ? "Seleccionar instalación" : "Seleccione primero una locación"} />
            </SelectTrigger>
            <SelectContent>
              {instalaciones
                .filter(inst => inst.locacion_id === formData.sector_id)
                .map((inst) => (
                  <SelectItem key={inst.id} value={inst.id.toString()}>
                    {inst.name}
                  </SelectItem>
                ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <label className="text-sm font-medium">Asset Type</label>
          <Select value={formData.asset_type?.toString() || ""} onValueChange={(value) => setFormData({ ...formData, asset_type: value ? parseInt(value) : null })}>
            <SelectTrigger>
              <SelectValue placeholder="Seleccionar tipo" />
            </SelectTrigger>
            <SelectContent>
              {assetTypes.map((type) => (
                <SelectItem key={type.id} value={type.id.toString()}>{type.name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <label className="text-sm font-medium">Nivel de Red</label>
          <Select value={formData.network_level?.toString() || ""} onValueChange={(value) => setFormData({ ...formData, network_level: value ? parseInt(value) : null })}>
            <SelectTrigger>
              <SelectValue placeholder="Seleccionar nivel" />
            </SelectTrigger>
            <SelectContent>
              {networkLevels.map((nl) => (
                <SelectItem key={nl.id} value={nl.id.toString()}>{nl.name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <label className="text-sm font-medium">Model</label>
          <Input
            value={formData.model || ""}
            onChange={(e) => setFormData({ ...formData, model: e.target.value })}
          />
        </div>
        <div>
          <label className="text-sm font-medium">Brand</label>
          <Input
            value={formData.brand || ""}
            onChange={(e) => setFormData({ ...formData, brand: e.target.value })}
          />
        </div>
        <div className="col-span-2">
          <label className="text-sm font-medium">Detalle</label>
          <textarea
            className="flex min-h-[80px] w-full rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            value={formData.detail}
            onChange={(e) => setFormData({ ...formData, detail: e.target.value })}
            placeholder="Detalles adicionales del dispositivo"
          />
        </div>
      </div>

      <div className="flex gap-2 justify-end">
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancelar
        </Button>
        <Button type="submit" disabled={mutation.isPending}>
          {mutation.isPending ? "Actualizando..." : "Actualizar Dispositivo"}
        </Button>
      </div>
    </form>
  );
}

function InterfaceForm({ deviceId, existingInterface, subnets, onSuccess, onCancel }: {
  deviceId: number;
  existingInterface: DeviceInterface | null;
  subnets: Subnet[];
  onSuccess: () => void;
  onCancel: () => void;
}) {
  const [formData, setFormData] = useState({
    name: existingInterface?.name || "",
    ip_address: existingInterface?.ip_address || "",
    mac_address: existingInterface?.mac_address || "",
    subnet_id: existingInterface?.subnet_id || null as number | null,
    netmask: existingInterface?.netmask || "",
    default_gateway: existingInterface?.default_gateway || "",
    is_primary: existingInterface?.is_primary || false,
    description: existingInterface?.description || "",
  });

  const [freeIPs, setFreeIPs] = useState<FreeIP[]>([]);
  const [loadingFreeIPs, setLoadingFreeIPs] = useState(false);
  const [ipMode, setIpMode] = useState<"select" | "manual">(existingInterface?.ip_address ? "manual" : "select");

  const loadFreeIPs = async (subnetId: number) => {
    setLoadingFreeIPs(true);
    try {
      const ips = await subnetService.getFreeIPs(subnetId, 100);
      setFreeIPs(ips);
    } catch {
      setFreeIPs([]);
    } finally {
      setLoadingFreeIPs(false);
    }
  };

  const mutation = useMutation({
    mutationFn: async () => {
      const data: DeviceInterfaceCreate = {
        name: formData.name,
        ip_address: formData.ip_address || null,
        mac_address: formData.mac_address || null,
        subnet_id: formData.subnet_id,
        netmask: formData.netmask || null,
        default_gateway: formData.default_gateway || null,
        is_primary: formData.is_primary,
        description: formData.description || null,
      };
      if (existingInterface) {
        return deviceService.updateInterface(deviceId, existingInterface.id, data);
      }
      return deviceService.createInterface(deviceId, data);
    },
    onSuccess: () => {
      onSuccess();
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    mutation.mutate();
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="text-sm font-medium">Nombre de interfaz *</label>
          <Input
            placeholder="eth0, NIC1, ens192..."
            value={formData.name}
            onChange={(e) => setFormData({ ...formData, name: e.target.value })}
            required
          />
        </div>
        <div>
          <label className="text-sm font-medium">Subred</label>
          <Select
            value={formData.subnet_id?.toString() || ""}
            onValueChange={(value) => {
              const subnetId = value ? parseInt(value) : null;
              const selectedSubnet = subnets.find(s => s.id === subnetId);
              setFormData({
                ...formData,
                subnet_id: subnetId,
                netmask: selectedSubnet?.netmask || formData.netmask,
                default_gateway: selectedSubnet?.default_gateway || formData.default_gateway,
                ip_address: "",
              });
              if (subnetId) {
                loadFreeIPs(subnetId);
              } else {
                setFreeIPs([]);
              }
            }}
          >
            <SelectTrigger>
              <SelectValue placeholder="Seleccionar subred" />
            </SelectTrigger>
            <SelectContent>
              {subnets.map((subnet) => (
                <SelectItem key={subnet.id} value={subnet.id.toString()}>
                  {subnet.name} ({subnet.subnet})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="col-span-2">
          <div className="flex items-center justify-between mb-1">
            <label className="text-sm font-medium">IP Address</label>
            <div className="flex gap-1">
              <Button
                type="button"
                size="sm"
                variant={ipMode === "select" ? "default" : "outline"}
                className="h-6 text-xs px-2"
                onClick={() => setIpMode("select")}
                disabled={!formData.subnet_id}
              >
                Seleccionar
              </Button>
              <Button
                type="button"
                size="sm"
                variant={ipMode === "manual" ? "default" : "outline"}
                className="h-6 text-xs px-2"
                onClick={() => setIpMode("manual")}
              >
                Manual
              </Button>
            </div>
          </div>
          {ipMode === "select" && formData.subnet_id ? (
            <div>
              {loadingFreeIPs ? (
                <div className="flex items-center gap-2 text-sm text-muted-foreground py-2">
                  <Loader2 className="h-4 w-4 animate-spin" /> Cargando IPs disponibles...
                </div>
              ) : (
                <>
                  <Select
                    value={formData.ip_address || ""}
                    onValueChange={(value) => setFormData({ ...formData, ip_address: value })}
                  >
                    <SelectTrigger>
                      <SelectValue placeholder={`Seleccionar IP (${freeIPs.length} disponibles)`} />
                    </SelectTrigger>
                    <SelectContent>
                      {freeIPs.map((fip) => (
                        <SelectItem key={fip.ip} value={fip.ip}>
                          {fip.ip}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <p className="text-xs text-muted-foreground mt-1">{freeIPs.length} IPs disponibles</p>
                </>
              )}
            </div>
          ) : (
            <Input
              placeholder="192.168.1.1"
              value={formData.ip_address}
              onChange={(e) => setFormData({ ...formData, ip_address: e.target.value })}
            />
          )}
        </div>
        <div>
          <label className="text-sm font-medium">MAC Address</label>
          <Input
            placeholder="00:11:22:33:44:55"
            value={formData.mac_address}
            onChange={(e) => setFormData({ ...formData, mac_address: e.target.value })}
          />
        </div>
        <div>
          <label className="text-sm font-medium">Netmask</label>
          <Input
            placeholder="255.255.255.0"
            value={formData.netmask}
            onChange={(e) => setFormData({ ...formData, netmask: e.target.value })}
          />
        </div>
        <div>
          <label className="text-sm font-medium">Default Gateway</label>
          <Input
            placeholder="192.168.1.254"
            value={formData.default_gateway}
            onChange={(e) => setFormData({ ...formData, default_gateway: e.target.value })}
          />
        </div>
        <div className="flex items-center gap-2 pt-6">
          <input
            type="checkbox"
            id="is_primary"
            checked={formData.is_primary}
            onChange={(e) => setFormData({ ...formData, is_primary: e.target.checked })}
            className="h-4 w-4"
          />
          <label htmlFor="is_primary" className="text-sm font-medium">Interfaz primaria</label>
        </div>
        <div className="col-span-2">
          <label className="text-sm font-medium">Descripción</label>
          <Input
            placeholder="Descripción opcional"
            value={formData.description}
            onChange={(e) => setFormData({ ...formData, description: e.target.value })}
          />
        </div>
      </div>

      <div className="flex gap-2 justify-end">
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancelar
        </Button>
        <Button type="submit" disabled={mutation.isPending}>
          {mutation.isPending ? "Guardando..." : existingInterface ? "Actualizar" : "Crear"}
        </Button>
      </div>
    </form>
  );
}
