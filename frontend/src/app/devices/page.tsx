"use client";

import { useEffect, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { deviceService, subnetService, assetTypeService, networkLevelService, locationService, sectorService, instalacionService, authService } from "@/lib/services";
import { Device, DeviceCreate, DeviceUpdate, DeviceInterface, DeviceInterfaceCreate, Subnet, AssetType, NetworkLevel, Location as LocationType, Sector, Instalacion, FreeIP, DevicePingResult, DeviceBulkUpdateResponse, DeviceBulkUpdateRequest, DeviceBulkRenameResponse } from "@/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { TableStyleSelector, tableStyles, useTableStyle } from "@/components/ui/table-style-selector";
import { Plus, Eye, Trash2, Key, Edit, Wifi, WifiOff, Loader2, Network, Star, MessageSquare, History, PencilLine, ListChecks, Columns3 } from "lucide-react";
import { DeviceNotes } from "@/components/device-notes";
import { DeviceHistoryTimeline } from "@/components/device-history-timeline";
import { LocationHierarchyFields } from "@/components/location-hierarchy-fields";
import { useTranslation } from "@/i18n/i18n-provider";

const DEVICE_COLUMNS: { key: string; label: string }[] = [
  { key: "hostname", label: "Hostname" },
  { key: "status", label: "Estado" },
  { key: "asset_type", label: "Tipo" },
  { key: "subnet", label: "Subred" },
  { key: "location", label: "Ubicación" },
  { key: "sector", label: "Locación" },
  { key: "instalacion", label: "Instalación" },
  { key: "primary_ip", label: "IP Primaria" },
  { key: "mac", label: "MAC" },
];
const DEVICE_COLUMNS_STORAGE_KEY = "devices_visible_columns";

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

  // Estado para contraseñas reveladas
  const [revealedPasswords, setRevealedPasswords] = useState<Record<number, string>>({});
  const [revealingCredential, setRevealingCredential] = useState<Record<number, boolean>>({});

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

  // Columnas visibles (persistido en localStorage)
  const [visibleColumns, setVisibleColumns] = useState<Set<string>>(
    new Set(DEVICE_COLUMNS.map((c) => c.key))
  );
  const [showColumnsPanel, setShowColumnsPanel] = useState(false);

  useEffect(() => {
    const stored = localStorage.getItem(DEVICE_COLUMNS_STORAGE_KEY);
    if (stored) {
      try {
        setVisibleColumns(new Set(JSON.parse(stored)));
      } catch {
        // ignorar preferencia corrupta, usar default
      }
    }
  }, []);

  const toggleColumn = (key: string) => {
    setVisibleColumns((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      localStorage.setItem(DEVICE_COLUMNS_STORAGE_KEY, JSON.stringify(Array.from(next)));
      return next;
    });
  };

  // Seleccion multiple + edicion en lote
  const [selectionMode, setSelectionMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [showBulkEditModal, setShowBulkEditModal] = useState(false);
  const [bulkEdit, setBulkEdit] = useState({
    location: { enabled: false, location_id: null as number | null, sector_id: null as number | null, instalacion_id: null as number | null },
    asset_type: { enabled: false, value: null as number | null },
    brand: { enabled: false, value: "" },
    model: { enabled: false, value: "" },
    name: { enabled: false, mode: "replace" as "replace" | "prefix" | "suffix", find: "", replace: "", prefix: "", suffix: "" },
  });
  const [bulkResult, setBulkResult] = useState<{ fields?: DeviceBulkUpdateResponse; rename?: DeviceBulkRenameResponse } | null>(null);

  const { data: devices, isLoading }: { data: Device[] | undefined; isLoading: boolean } = useQuery({
    queryKey: ["devices"],
    queryFn: () => deviceService.getDevices(),
  });

  const computeRenamedName = (originalName: string) => {
    const { mode, find, replace, prefix, suffix } = bulkEdit.name;
    if (mode === "replace") return find ? originalName.split(find).join(replace) : originalName;
    if (mode === "prefix") return `${prefix}${originalName}`;
    return `${originalName}${suffix}`;
  };

  const renamePreview = bulkEdit.name.enabled
    ? Array.from(selectedIds)
        .map((id) => devices?.find((d) => d.id === id))
        .filter((d): d is Device => !!d)
        .map((d) => ({ id: d.id, oldName: d.name, newName: computeRenamedName(d.name) }))
    : [];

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

  const bulkApplyMutation = useMutation({
    mutationFn: async () => {
      const result: { fields?: DeviceBulkUpdateResponse; rename?: DeviceBulkRenameResponse } = {};

      const hasFieldChanges = bulkEdit.location.enabled || bulkEdit.asset_type.enabled || bulkEdit.brand.enabled || bulkEdit.model.enabled;
      if (hasFieldChanges) {
        const payload: DeviceBulkUpdateRequest = { ids: Array.from(selectedIds) };
        if (bulkEdit.location.enabled) {
          payload.location_id = bulkEdit.location.location_id;
          payload.sector_id = bulkEdit.location.sector_id;
          payload.instalacion_id = bulkEdit.location.instalacion_id;
        }
        if (bulkEdit.asset_type.enabled) payload.asset_type = bulkEdit.asset_type.value;
        if (bulkEdit.brand.enabled) payload.brand = bulkEdit.brand.value;
        if (bulkEdit.model.enabled) payload.model = bulkEdit.model.value;
        result.fields = await deviceService.bulkUpdateDevices(payload);
      }

      if (bulkEdit.name.enabled && renamePreview.length > 0) {
        result.rename = await deviceService.bulkRenameDevices({
          items: renamePreview.map((r) => ({ id: r.id, name: r.newName })),
        });
      }

      return result;
    },
    onSuccess: (data) => {
      setBulkResult(data);
      queryClient.invalidateQueries({ queryKey: ["devices"] });
    },
  });

  const toggleSelected = (id: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleSelectAll = () => {
    if (!filteredDevices) return;
    const allSelected = filteredDevices.every((d) => selectedIds.has(d.id));
    setSelectedIds(allSelected ? new Set() : new Set(filteredDevices.map((d) => d.id)));
  };

  const handleOpenBulkEdit = () => {
    setBulkEdit({
      location: { enabled: false, location_id: null, sector_id: null, instalacion_id: null },
      asset_type: { enabled: false, value: null },
      brand: { enabled: false, value: "" },
      model: { enabled: false, value: "" },
      name: { enabled: false, mode: "replace", find: "", replace: "", prefix: "", suffix: "" },
    });
    setBulkResult(null);
    setShowBulkEditModal(true);
  };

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
    if (showCredentials === deviceId) {
      setShowCredentials(null);
      setRevealedPasswords({});
    } else {
      setShowCredentials(deviceId);
      setRevealedPasswords({});
    }
  };

  const handleRevealPassword = async (credentialId: number) => {
    setRevealingCredential(prev => ({ ...prev, [credentialId]: true }));
    try {
      const data = await deviceService.revealCredential(credentialId);
      setRevealedPasswords(prev => ({ ...prev, [credentialId]: data.password }));
    } catch {
      setRevealedPasswords(prev => ({ ...prev, [credentialId]: "Error al obtener contraseña" }));
    } finally {
      setRevealingCredential(prev => ({ ...prev, [credentialId]: false }));
    }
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
            <Button
              variant={selectionMode ? "secondary" : "outline"}
              onClick={() => {
                const next = !selectionMode;
                setSelectionMode(next);
                if (!next) setSelectedIds(new Set());
              }}
              title="Edición en lote"
            >
              <ListChecks className="h-4 w-4 mr-2" /> Edición en lote
            </Button>
            <Button variant={showColumnsPanel ? "secondary" : "outline"} onClick={() => setShowColumnsPanel(!showColumnsPanel)}>
              <Columns3 className="h-4 w-4 mr-2" /> Columnas
            </Button>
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

        {/* Panel de Columnas visibles */}
        {showColumnsPanel && (
          <Card className="mb-6">
            <CardContent className="pt-6">
              <h3 className="text-sm font-semibold mb-3">Columnas visibles</h3>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                {DEVICE_COLUMNS.map((col) => (
                  <label key={col.key} className="flex items-center gap-2 text-sm">
                    <Checkbox
                      checked={visibleColumns.has(col.key)}
                      onCheckedChange={() => toggleColumn(col.key)}
                    />
                    {col.label}
                  </label>
                ))}
              </div>
            </CardContent>
          </Card>
        )}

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

        {selectedIds.size > 0 && (
          <div className="flex items-center justify-between mb-3 px-3 py-2 rounded-md border bg-muted/50">
            <span className="text-sm font-medium">{selectedIds.size} seleccionado{selectedIds.size > 1 ? "s" : ""}</span>
            <div className="flex gap-2">
              <Button size="sm" onClick={handleOpenBulkEdit}>
                <PencilLine className="mr-2 h-4 w-4" /> Editar en lote
              </Button>
              <Button size="sm" variant="outline" onClick={() => setSelectedIds(new Set())}>
                Cancelar selección
              </Button>
            </div>
          </div>
        )}

        <div className="border rounded-md overflow-hidden">
          <Table className={tableStyles[tableStyle].tableClass}>
            <TableHeader>
              <TableRow>
                {selectionMode && (
                  <TableHead className={tableStyles[tableStyle].cellClass}>
                    <Checkbox
                      checked={!!filteredDevices?.length && filteredDevices.every((d) => selectedIds.has(d.id))}
                      onCheckedChange={toggleSelectAll}
                    />
                  </TableHead>
                )}
                <TableHead className={tableStyles[tableStyle].cellClass}>Nombre</TableHead>
                {visibleColumns.has("hostname") && <TableHead className={tableStyles[tableStyle].cellClass}>Hostname</TableHead>}
                {visibleColumns.has("status") && <TableHead className={tableStyles[tableStyle].cellClass}>Estado</TableHead>}
                {visibleColumns.has("asset_type") && <TableHead className={tableStyles[tableStyle].cellClass}>Tipo</TableHead>}
                {visibleColumns.has("subnet") && <TableHead className={tableStyles[tableStyle].cellClass}>Subred</TableHead>}
                {visibleColumns.has("location") && <TableHead className={tableStyles[tableStyle].cellClass}>Ubicación</TableHead>}
                {visibleColumns.has("sector") && <TableHead className={tableStyles[tableStyle].cellClass}>Locación</TableHead>}
                {visibleColumns.has("instalacion") && <TableHead className={tableStyles[tableStyle].cellClass}>Instalación</TableHead>}
                {visibleColumns.has("primary_ip") && <TableHead className={tableStyles[tableStyle].cellClass}>IP Primaria</TableHead>}
                {visibleColumns.has("mac") && <TableHead className={tableStyles[tableStyle].cellClass}>MAC</TableHead>}
                <TableHead className={`text-right ${tableStyles[tableStyle].cellClass}`}>Acciones</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filteredDevices?.map((device) => (
                <TableRow key={device.id} className={tableStyles[tableStyle].rowClass}>
                  {selectionMode && (
                    <TableCell className={tableStyles[tableStyle].cellClass}>
                      <Checkbox checked={selectedIds.has(device.id)} onCheckedChange={() => toggleSelected(device.id)} />
                    </TableCell>
                  )}
                  <TableCell className={`font-medium ${tableStyles[tableStyle].cellClass}`}>{device.name}</TableCell>
                  {visibleColumns.has("hostname") && (
                    <TableCell className={tableStyles[tableStyle].cellClass}>{device.hostname || "-"}</TableCell>
                  )}
                  {visibleColumns.has("status") && (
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
                  )}
                  {visibleColumns.has("asset_type") && (
                    <TableCell className={tableStyles[tableStyle].cellClass}>{device.asset_type_name || "-"}</TableCell>
                  )}
                  {visibleColumns.has("subnet") && (
                    <TableCell className={tableStyles[tableStyle].cellClass}>{device.primary_subnet_name || "-"}</TableCell>
                  )}
                  {visibleColumns.has("location") && (
                    <TableCell className={tableStyles[tableStyle].cellClass}>{device.location_name || "-"}</TableCell>
                  )}
                  {visibleColumns.has("sector") && (
                    <TableCell className={tableStyles[tableStyle].cellClass}>{device.sector_name || "-"}</TableCell>
                  )}
                  {visibleColumns.has("instalacion") && (
                    <TableCell className={tableStyles[tableStyle].cellClass}>{device.instalacion_name || "-"}</TableCell>
                  )}
                  {visibleColumns.has("primary_ip") && (
                    <TableCell className={`font-mono ${tableStyle === "compact" ? "text-xs" : "text-sm"} ${tableStyles[tableStyle].cellClass}`}>
                      {device.primary_ip || "-"}
                      {device.interfaces?.length > 1 && <span className="text-muted-foreground ml-1">(+{device.interfaces.length - 1})</span>}
                    </TableCell>
                  )}
                  {visibleColumns.has("mac") && (
                    <TableCell className={tableStyles[tableStyle].cellClass}>{device.primary_mac || "-"}</TableCell>
                  )}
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
                      {revealedPasswords[cred.id] ? (
                        <div className="mt-2 flex items-center gap-2">
                          <span className="text-xs text-muted-foreground">Contraseña:</span>
                          <code className="text-sm font-mono bg-muted px-2 py-0.5 rounded select-all">
                            {revealedPasswords[cred.id]}
                          </code>
                        </div>
                      ) : (
                        <Button
                          size="sm"
                          variant="outline"
                          className="mt-2"
                          disabled={revealingCredential[cred.id]}
                          onClick={() => handleRevealPassword(cred.id)}
                        >
                          {revealingCredential[cred.id] ? (
                            <Loader2 className="h-3 w-3 mr-2 animate-spin" />
                          ) : (
                            <Eye className="h-3 w-3 mr-2" />
                          )}
                          Mostrar
                        </Button>
                      )}
                    </div>
                  ))}
                </div>
              )}
              <Button variant="outline" className="mt-4" onClick={() => { setShowCredentials(null); setRevealedPasswords({}); }}>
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

        {showBulkEditModal && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-lg w-full max-h-[90vh] overflow-y-auto">
              <h2 className="text-xl font-bold mb-1">Editar en lote</h2>
              <p className="text-sm text-muted-foreground mb-4">
                {selectedIds.size} dispositivo{selectedIds.size > 1 ? "s" : ""} seleccionado{selectedIds.size > 1 ? "s" : ""}. Solo se aplican los campos marcados.
              </p>

              {bulkResult ? (
                <div className="space-y-4">
                  {bulkResult.fields && (
                    <p className="text-sm">
                      Campos: se actualizaron {bulkResult.fields.updated_count} de {selectedIds.size} dispositivos.
                    </p>
                  )}
                  {bulkResult.rename && (
                    <p className="text-sm">
                      Nombres: se actualizaron {bulkResult.rename.updated_count} de {renamePreview.length} dispositivos.
                    </p>
                  )}
                  {(bulkResult.fields?.skipped.length || bulkResult.rename?.skipped.length) ? (
                    <div className="border rounded-md divide-y">
                      {[...(bulkResult.fields?.skipped || []), ...(bulkResult.rename?.skipped || [])].map((s, i) => (
                        <div key={`${s.id}-${i}`} className="flex justify-between px-3 py-2 text-sm">
                          <span>ID {s.id}</span>
                          <span className="text-muted-foreground">{s.reason}</span>
                        </div>
                      ))}
                    </div>
                  ) : null}
                  <div className="flex justify-end">
                    <Button
                      onClick={() => {
                        setShowBulkEditModal(false);
                        setSelectedIds(new Set());
                        setBulkResult(null);
                      }}
                    >
                      Cerrar
                    </Button>
                  </div>
                </div>
              ) : (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    bulkApplyMutation.mutate();
                  }}
                  className="space-y-4"
                >
                  <div className="border rounded-md p-3 space-y-3">
                    <label className="flex items-center gap-2 text-sm font-medium">
                      <Checkbox
                        checked={bulkEdit.location.enabled}
                        onCheckedChange={(checked) =>
                          setBulkEdit({ ...bulkEdit, location: { ...bulkEdit.location, enabled: !!checked } })
                        }
                      />
                      Ubicación / Locación / Instalación
                    </label>
                    {bulkEdit.location.enabled && (
                      <div className="grid grid-cols-1 gap-2 pl-6">
                        <Select
                          value={bulkEdit.location.location_id?.toString() || ""}
                          onValueChange={(v) =>
                            setBulkEdit({
                              ...bulkEdit,
                              location: { ...bulkEdit.location, location_id: v ? parseInt(v) : null, sector_id: null, instalacion_id: null },
                            })
                          }
                        >
                          <SelectTrigger><SelectValue placeholder="Ubicación" /></SelectTrigger>
                          <SelectContent>
                            {locations?.map((l) => (
                              <SelectItem key={l.id} value={l.id.toString()}>{l.name}</SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                        <Select
                          value={bulkEdit.location.sector_id?.toString() || ""}
                          onValueChange={(v) =>
                            setBulkEdit({ ...bulkEdit, location: { ...bulkEdit.location, sector_id: v ? parseInt(v) : null, instalacion_id: null } })
                          }
                          disabled={!bulkEdit.location.location_id}
                        >
                          <SelectTrigger><SelectValue placeholder="Locación" /></SelectTrigger>
                          <SelectContent>
                            {sectors?.filter((s) => s.location_id === bulkEdit.location.location_id).map((s) => (
                              <SelectItem key={s.id} value={s.id.toString()}>{s.name}</SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                        <Select
                          value={bulkEdit.location.instalacion_id?.toString() || ""}
                          onValueChange={(v) =>
                            setBulkEdit({ ...bulkEdit, location: { ...bulkEdit.location, instalacion_id: v ? parseInt(v) : null } })
                          }
                          disabled={!bulkEdit.location.sector_id}
                        >
                          <SelectTrigger><SelectValue placeholder="Instalación" /></SelectTrigger>
                          <SelectContent>
                            {instalaciones?.filter((i) => i.locacion_id === bulkEdit.location.sector_id).map((i) => (
                              <SelectItem key={i.id} value={i.id.toString()}>{i.name}</SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                    )}
                  </div>

                  <div className="border rounded-md p-3 space-y-3">
                    <label className="flex items-center gap-2 text-sm font-medium">
                      <Checkbox
                        checked={bulkEdit.asset_type.enabled}
                        onCheckedChange={(checked) =>
                          setBulkEdit({ ...bulkEdit, asset_type: { ...bulkEdit.asset_type, enabled: !!checked } })
                        }
                      />
                      Tipo de activo
                    </label>
                    {bulkEdit.asset_type.enabled && (
                      <div className="pl-6">
                        <Select
                          value={bulkEdit.asset_type.value?.toString() || ""}
                          onValueChange={(v) => setBulkEdit({ ...bulkEdit, asset_type: { enabled: true, value: v ? parseInt(v) : null } })}
                        >
                          <SelectTrigger><SelectValue placeholder="Tipo de activo" /></SelectTrigger>
                          <SelectContent>
                            {assetTypes?.map((at) => (
                              <SelectItem key={at.id} value={at.id.toString()}>{at.name}</SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                    )}
                  </div>

                  <div className="border rounded-md p-3 space-y-3">
                    <label className="flex items-center gap-2 text-sm font-medium">
                      <Checkbox
                        checked={bulkEdit.brand.enabled}
                        onCheckedChange={(checked) => setBulkEdit({ ...bulkEdit, brand: { ...bulkEdit.brand, enabled: !!checked } })}
                      />
                      Marca
                    </label>
                    {bulkEdit.brand.enabled && (
                      <div className="pl-6">
                        <Input
                          value={bulkEdit.brand.value}
                          onChange={(e) => setBulkEdit({ ...bulkEdit, brand: { enabled: true, value: e.target.value } })}
                          placeholder="Marca"
                        />
                      </div>
                    )}
                  </div>

                  <div className="border rounded-md p-3 space-y-3">
                    <label className="flex items-center gap-2 text-sm font-medium">
                      <Checkbox
                        checked={bulkEdit.model.enabled}
                        onCheckedChange={(checked) => setBulkEdit({ ...bulkEdit, model: { ...bulkEdit.model, enabled: !!checked } })}
                      />
                      Modelo
                    </label>
                    {bulkEdit.model.enabled && (
                      <div className="pl-6">
                        <Input
                          value={bulkEdit.model.value}
                          onChange={(e) => setBulkEdit({ ...bulkEdit, model: { enabled: true, value: e.target.value } })}
                          placeholder="Modelo"
                        />
                      </div>
                    )}
                  </div>

                  <div className="border rounded-md p-3 space-y-3">
                    <label className="flex items-center gap-2 text-sm font-medium">
                      <Checkbox
                        checked={bulkEdit.name.enabled}
                        onCheckedChange={(checked) => setBulkEdit({ ...bulkEdit, name: { ...bulkEdit.name, enabled: !!checked } })}
                      />
                      Nombre (buscar/reemplazar, prefijo o sufijo)
                    </label>
                    {bulkEdit.name.enabled && (
                      <div className="pl-6 space-y-3">
                        <Select
                          value={bulkEdit.name.mode}
                          onValueChange={(v) => setBulkEdit({ ...bulkEdit, name: { ...bulkEdit.name, mode: v as "replace" | "prefix" | "suffix" } })}
                        >
                          <SelectTrigger><SelectValue /></SelectTrigger>
                          <SelectContent>
                            <SelectItem value="replace">Reemplazar texto</SelectItem>
                            <SelectItem value="prefix">Agregar prefijo</SelectItem>
                            <SelectItem value="suffix">Agregar sufijo</SelectItem>
                          </SelectContent>
                        </Select>

                        {bulkEdit.name.mode === "replace" && (
                          <div className="grid grid-cols-2 gap-2">
                            <Input
                              placeholder="Buscar"
                              value={bulkEdit.name.find}
                              onChange={(e) => setBulkEdit({ ...bulkEdit, name: { ...bulkEdit.name, find: e.target.value } })}
                            />
                            <Input
                              placeholder="Reemplazar por"
                              value={bulkEdit.name.replace}
                              onChange={(e) => setBulkEdit({ ...bulkEdit, name: { ...bulkEdit.name, replace: e.target.value } })}
                            />
                          </div>
                        )}
                        {bulkEdit.name.mode === "prefix" && (
                          <Input
                            placeholder="Prefijo"
                            value={bulkEdit.name.prefix}
                            onChange={(e) => setBulkEdit({ ...bulkEdit, name: { ...bulkEdit.name, prefix: e.target.value } })}
                          />
                        )}
                        {bulkEdit.name.mode === "suffix" && (
                          <Input
                            placeholder="Sufijo"
                            value={bulkEdit.name.suffix}
                            onChange={(e) => setBulkEdit({ ...bulkEdit, name: { ...bulkEdit.name, suffix: e.target.value } })}
                          />
                        )}

                        <div>
                          <p className="text-xs text-muted-foreground mb-1">Vista previa:</p>
                          <div className="border rounded-md divide-y max-h-40 overflow-y-auto">
                            {renamePreview.map((r) => (
                              <div key={r.id} className="flex items-center justify-between px-3 py-1.5 text-xs gap-2">
                                <span className="text-muted-foreground truncate">{r.oldName}</span>
                                <span>→</span>
                                <span className="font-medium truncate">{r.newName}</span>
                              </div>
                            ))}
                          </div>
                        </div>
                      </div>
                    )}
                  </div>

                  {bulkApplyMutation.isError && (
                    <p className="text-sm text-destructive">No se pudo aplicar la edición en lote.</p>
                  )}

                  <div className="flex gap-2 justify-end">
                    <Button type="button" variant="outline" onClick={() => setShowBulkEditModal(false)}>
                      Cancelar
                    </Button>
                    <Button
                      type="submit"
                      disabled={
                        bulkApplyMutation.isPending ||
                        !(bulkEdit.location.enabled || bulkEdit.asset_type.enabled || bulkEdit.brand.enabled || bulkEdit.model.enabled || bulkEdit.name.enabled)
                      }
                    >
                      {bulkApplyMutation.isPending ? "Aplicando..." : `Aplicar a ${selectedIds.size} dispositivos`}
                    </Button>
                  </div>
                </form>
              )}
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
                        <TableCell className="font-mono">{iface.subnet_gateway || "-"}</TableCell>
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

function CreateDeviceForm({ onSuccess, onCancel, assetTypes, locations, sectors, instalaciones }: { onSuccess: () => void; onCancel: () => void; assetTypes: AssetType[]; locations: LocationType[]; sectors: Sector[]; instalaciones: Instalacion[] }) {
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
    monitoring_enabled: true,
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
        <LocationHierarchyFields
          value={{ location_id: formData.location_id, sector_id: formData.sector_id, instalacion_id: formData.instalacion_id }}
          onChange={(v) => setFormData({ ...formData, ...v })}
          locations={locations}
          sectors={sectors}
          instalaciones={instalaciones}
        />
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
        <div className="col-span-2 flex items-center gap-2">
          <Checkbox
            checked={formData.monitoring_enabled}
            onCheckedChange={(checked) => setFormData({ ...formData, monitoring_enabled: !!checked })}
          />
          <label className="text-sm font-medium">Monitoreo habilitado (ping periódico)</label>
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

function EditDeviceForm({ device, onSuccess, onCancel, assetTypes, locations, sectors, instalaciones }: { device: Device; onSuccess: () => void; onCancel: () => void; assetTypes: AssetType[]; locations: LocationType[]; sectors: Sector[]; instalaciones: Instalacion[] }) {
  const [formData, setFormData] = useState({
    name: device.name,
    hostname: device.hostname || null,
    model: device.model || null,
    brand: device.brand || null,
    asset_type: device.asset_type || null,
    location_id: device.location_id || null,
    sector_id: device.sector_id || null,
    instalacion_id: device.instalacion_id || null,
    detail: device.detail || "",
    monitoring_enabled: device.monitoring_enabled,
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
        <LocationHierarchyFields
          value={{ location_id: formData.location_id, sector_id: formData.sector_id, instalacion_id: formData.instalacion_id }}
          onChange={(v) => setFormData({ ...formData, ...v })}
          locations={locations}
          sectors={sectors}
          instalaciones={instalaciones}
        />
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
        <div className="col-span-2 flex items-center gap-2">
          <Checkbox
            checked={formData.monitoring_enabled}
            onCheckedChange={(checked) => setFormData({ ...formData, monitoring_enabled: !!checked })}
          />
          <label className="text-sm font-medium">Monitoreo habilitado (ping periódico)</label>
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
              setFormData({
                ...formData,
                subnet_id: subnetId,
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
