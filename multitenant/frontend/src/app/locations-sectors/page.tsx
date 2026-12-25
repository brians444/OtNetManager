"use client";

import { useMemo, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { locationService, sectorService, instalacionService, instalacionTemplateService, subnetService, assetTypeService } from "@/lib/services";
import { Location, Sector, LocationCreate, LocationUpdate, SectorCreate, SectorUpdate, Instalacion, InstalacionCreate, InstalacionUpdate, InstalacionTemplate, InstalacionTemplateCreate, InstalacionTemplateUpdate, InstalacionTemplateItemCreate, ApplyInstalacionTemplateResponse } from "@/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Combobox } from "@/components/ui/combobox";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { TableStyleSelector, tableStyles, useTableStyle } from "@/components/ui/table-style-selector";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Plus, Edit, Trash2, MapPin, Building, Warehouse, LayoutTemplate, Layers, X } from "lucide-react";
import { useTranslation } from "@/i18n/i18n-provider";
import { usePermissions } from "@/lib/permissions";
import { FilterButton, FilterPanel, ListPagination, NoMatches } from "@/components/list-filters";
import { useListFilters, type FilterField } from "@/lib/list-filters";
import { Checkbox } from "@/components/ui/checkbox";
import { BulkEditButton, BulkEditDialog, BulkSelectionBar, type BulkChanges } from "@/components/bulk-edit";
import { useBulkSelection } from "@/lib/bulk-edit";

export default function LocationsSectorsPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const { can } = usePermissions();
  const [showLocationModal, setShowLocationModal] = useState(false);
  const [showSectorModal, setShowSectorModal] = useState(false);
  const [showInstalacionModal, setShowInstalacionModal] = useState(false);
  const [selectedLocation, setSelectedLocation] = useState<Location | null>(null);
  const [selectedSector, setSelectedSector] = useState<Sector | null>(null);
  const [selectedInstalacion, setSelectedInstalacion] = useState<Instalacion | null>(null);

  // Form states
  const [locationForm, setLocationForm] = useState<LocationCreate>({ name: "", description: "" });
  const [sectorForm, setSectorForm] = useState<SectorCreate>({ name: "", location_id: null, description: "" });
  const [instalacionForm, setInstalacionForm] = useState<InstalacionCreate>({ name: "", locacion_id: null, description: "" });

  // Plantillas de instalacion
  const [showTemplateModal, setShowTemplateModal] = useState(false);
  const [selectedTemplate, setSelectedTemplate] = useState<InstalacionTemplate | null>(null);
  const [templateForm, setTemplateForm] = useState<InstalacionTemplateCreate>({ name: "", description: "", items: [] });

  const [showApplyModal, setShowApplyModal] = useState(false);
  const [applyingInstalacion, setApplyingInstalacion] = useState<Instalacion | null>(null);
  const [applyForm, setApplyForm] = useState<{ template_id: number | null; subnet_id: number | null }>({ template_id: null, subnet_id: null });
  const [applyStep, setApplyStep] = useState<"select" | "review">("select");
  const [applyItems, setApplyItems] = useState<{ item_id: number; item_label: string; device_name: string; ip_address: string; ip_mode: "select" | "manual" }[]>([]);
  const [availableFreeIps, setAvailableFreeIps] = useState<string[]>([]);
  const [applyItemsLoading, setApplyItemsLoading] = useState(false);
  const [applyResult, setApplyResult] = useState<ApplyInstalacionTemplateResponse | null>(null);

  // Table style
  const { tableStyle, setTableStyle } = useTableStyle();

  const { data: locations, isLoading: locationsLoading } = useQuery({
    queryKey: ["locations"],
    queryFn: () => locationService.getLocations(),
  });

  const { data: sectors, isLoading: sectorsLoading } = useQuery({
    queryKey: ["sectors"],
    queryFn: () => sectorService.getSectors(),
  });

  const { data: instalaciones, isLoading: instalacionesLoading } = useQuery({
    queryKey: ["instalaciones"],
    queryFn: () => instalacionService.getInstalaciones(),
  });

  const { data: templates, isLoading: templatesLoading } = useQuery({
    queryKey: ["instalacion-templates"],
    queryFn: () => instalacionTemplateService.getTemplates(),
  });

  const { data: subnets } = useQuery({
    queryKey: ["subnets"],
    queryFn: () => subnetService.getSubnets(),
  });

  const { data: assetTypes } = useQuery({
    queryKey: ["asset-types"],
    queryFn: () => assetTypeService.getAssetTypes(),
  });

  // Filtros y paginacion de cada pestana
  const locationOptions = useMemo(
    () => (locations || []).map((l) => ({ value: l.id.toString(), label: l.name })),
    [locations]
  );
  const locationFilterFields = useMemo<FilterField<Location>[]>(() => [
    { key: "name", label: "Nombre", type: "text", value: (l) => l.name },
    { key: "description", label: "Descripción", type: "text", value: (l) => l.description },
  ], []);
  const sectorFilterFields = useMemo<FilterField<Sector>[]>(() => [
    { key: "name", label: "Nombre", type: "text", value: (s) => s.name },
    { key: "location", label: "Ubicación", type: "select", value: (s) => s.location_id, options: locationOptions },
    { key: "description", label: "Descripción", type: "text", value: (s) => s.description },
  ], [locationOptions]);
  const instalacionFilterFields = useMemo<FilterField<Instalacion>[]>(() => {
    const sectorById = new Map((sectors || []).map((s) => [s.id, s]));
    return [
      { key: "name", label: "Nombre", type: "text", value: (i) => i.name },
      {
        key: "location", label: "Ubicación", type: "select",
        value: (i) => sectorById.get(i.locacion_id)?.location_id, options: locationOptions,
      },
      {
        key: "sector", label: "Locación", type: "select", value: (i) => i.locacion_id,
        options: (sectors || []).map((s) => ({
          value: s.id.toString(),
          label: s.location_name ? `${s.name} (${s.location_name})` : s.name,
        })),
      },
      { key: "description", label: "Descripción", type: "text", value: (i) => i.description },
    ];
  }, [sectors, locationOptions]);
  const locationList = useListFilters(locations, locationFilterFields);
  const sectorList = useListFilters(sectors, sectorFilterFields);
  const instalacionList = useListFilters(instalaciones, instalacionFilterFields);

  // Edicion en lote de locaciones e instalaciones
  const sectorSelection = useBulkSelection();
  const instalacionSelection = useBulkSelection();
  const [bulkTarget, setBulkTarget] = useState<"sectors" | "instalaciones" | null>(null);
  const closeBulkEdit = (changed: boolean) => {
    if (changed) {
      ["sectors", "instalaciones", "locations", "devices"].forEach((key) =>
        queryClient.invalidateQueries({ queryKey: [key] })
      );
      (bulkTarget === "sectors" ? sectorSelection : instalacionSelection).clear();
    }
    setBulkTarget(null);
  };
  const applySectorBulk = (changes: BulkChanges) =>
    sectorService.bulkUpdateSectors({
      ids: Array.from(sectorSelection.selectedIds),
      location_id: changes.parentId,
      description: changes.description,
      names: changes.names,
    });
  const applyInstalacionBulk = (changes: BulkChanges) =>
    instalacionService.bulkUpdateInstalaciones({
      ids: Array.from(instalacionSelection.selectedIds),
      locacion_id: changes.parentId,
      description: changes.description,
      names: changes.names,
    });

  // Location mutations
  const createLocationMutation = useMutation({
    mutationFn: (location: LocationCreate) => locationService.createLocation(location),
    onSuccess: () => {
      setShowLocationModal(false);
      setSelectedLocation(null);
      setLocationForm({ name: "", description: "" });
      queryClient.invalidateQueries({ queryKey: ["locations"] });
      queryClient.invalidateQueries({ queryKey: ["sectors"] });
    },
  });

  const updateLocationMutation = useMutation({
    mutationFn: ({ id, location }: { id: number; location: LocationUpdate }) =>
      locationService.updateLocation(id, location),
    onSuccess: () => {
      setShowLocationModal(false);
      setSelectedLocation(null);
      setLocationForm({ name: "", description: "" });
      queryClient.invalidateQueries({ queryKey: ["locations"] });
      queryClient.invalidateQueries({ queryKey: ["sectors"] });
    },
  });

  const deleteLocationMutation = useMutation({
    mutationFn: (id: number) => locationService.deleteLocation(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["locations"] });
      queryClient.invalidateQueries({ queryKey: ["sectors"] });
    },
  });

  // Sector mutations (now "Locaciones")
  const createSectorMutation = useMutation({
    mutationFn: (sector: SectorCreate) => sectorService.createSector(sector),
    onSuccess: () => {
      setShowSectorModal(false);
      setSelectedSector(null);
      setSectorForm({ name: "", location_id: 0, description: "" });
      queryClient.invalidateQueries({ queryKey: ["sectors"] });
      queryClient.invalidateQueries({ queryKey: ["instalaciones"] });
    },
  });

  const updateSectorMutation = useMutation({
    mutationFn: ({ id, sector }: { id: number; sector: SectorUpdate }) =>
      sectorService.updateSector(id, sector),
    onSuccess: () => {
      setShowSectorModal(false);
      setSelectedSector(null);
      setSectorForm({ name: "", location_id: null, description: "" });
      queryClient.invalidateQueries({ queryKey: ["sectors"] });
      queryClient.invalidateQueries({ queryKey: ["locations"] });
      queryClient.invalidateQueries({ queryKey: ["instalaciones"] });
    },
  });

  const deleteSectorMutation = useMutation({
    mutationFn: (id: number) => sectorService.deleteSector(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["sectors"] });
      queryClient.invalidateQueries({ queryKey: ["locations"] });
      queryClient.invalidateQueries({ queryKey: ["instalaciones"] });
    },
  });

  // Instalacion mutations
  const createInstalacionMutation = useMutation({
    mutationFn: (instalacion: InstalacionCreate) => instalacionService.createInstalacion(instalacion),
    onSuccess: () => {
      setShowInstalacionModal(false);
      setSelectedInstalacion(null);
      setInstalacionForm({ name: "", locacion_id: null, description: "" });
      queryClient.invalidateQueries({ queryKey: ["instalaciones"] });
    },
  });

  const updateInstalacionMutation = useMutation({
    mutationFn: ({ id, instalacion }: { id: number; instalacion: InstalacionUpdate }) =>
      instalacionService.updateInstalacion(id, instalacion),
    onSuccess: () => {
      setShowInstalacionModal(false);
      setSelectedInstalacion(null);
      setInstalacionForm({ name: "", locacion_id: null, description: "" });
      queryClient.invalidateQueries({ queryKey: ["instalaciones"] });
    },
  });

  const deleteInstalacionMutation = useMutation({
    mutationFn: (id: number) => instalacionService.deleteInstalacion(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["instalaciones"] });
    },
  });

  // Plantillas de instalacion
  const createTemplateMutation = useMutation({
    mutationFn: (template: InstalacionTemplateCreate) => instalacionTemplateService.createTemplate(template),
    onSuccess: () => {
      setShowTemplateModal(false);
      setSelectedTemplate(null);
      setTemplateForm({ name: "", description: "", items: [] });
      queryClient.invalidateQueries({ queryKey: ["instalacion-templates"] });
    },
  });

  const updateTemplateMutation = useMutation({
    mutationFn: ({ id, template }: { id: number; template: InstalacionTemplateUpdate }) =>
      instalacionTemplateService.updateTemplate(id, template),
    onSuccess: () => {
      setShowTemplateModal(false);
      setSelectedTemplate(null);
      setTemplateForm({ name: "", description: "", items: [] });
      queryClient.invalidateQueries({ queryKey: ["instalacion-templates"] });
    },
  });

  const deleteTemplateMutation = useMutation({
    mutationFn: (id: number) => instalacionTemplateService.deleteTemplate(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["instalacion-templates"] });
    },
  });

  const applyTemplateMutation = useMutation({
    mutationFn: () =>
      instalacionTemplateService.applyTemplate({
        template_id: applyForm.template_id as number,
        instalacion_id: applyingInstalacion!.id,
        subnet_id: applyForm.subnet_id as number,
        ip_overrides: applyItems.map((it) => ({ item_id: it.item_id, ip_address: it.ip_address, device_name: it.device_name })),
      }),
    onSuccess: (data) => {
      setApplyResult(data);
      queryClient.invalidateQueries({ queryKey: ["devices"] });
      queryClient.invalidateQueries({ queryKey: ["subnets"] });
    },
  });

  const handleCreateLocation = () => {
    setSelectedLocation(null);
    setLocationForm({ name: "", description: "" });
    setShowLocationModal(true);
  };

  const handleEditLocation = (location: Location) => {
    setSelectedLocation(location);
    setLocationForm({
      name: location.name,
      description: location.description || ""
    });
    setShowLocationModal(true);
  };

  const handleDeleteLocation = (id: number) => {
    if (confirm(t("locationsSectors.confirmDeleteLocation"))) {
      deleteLocationMutation.mutate(id);
    }
  };

  const handleCreateSector = () => {
    setSelectedSector(null);
    setSectorForm({ name: "", location_id: null, description: "" });
    setShowSectorModal(true);
  };

  const handleEditSector = (sector: Sector) => {
    setSelectedSector(sector);
    setSectorForm({
      name: sector.name,
      location_id: sector.location_id || null,
      description: sector.description || ""
    });
    setShowSectorModal(true);
  };

  const handleDeleteSector = (id: number) => {
    if (confirm(t("locationsSectors.confirmDeleteSector"))) {
      deleteSectorMutation.mutate(id);
    }
  };

  const handleCreateInstalacion = () => {
    setSelectedInstalacion(null);
    setInstalacionForm({ name: "", locacion_id: null, description: "" });
    setShowInstalacionModal(true);
  };

  const handleEditInstalacion = (instalacion: Instalacion) => {
    setSelectedInstalacion(instalacion);
    setInstalacionForm({
      name: instalacion.name,
      locacion_id: instalacion.locacion_id || null,
      description: instalacion.description || ""
    });
    setShowInstalacionModal(true);
  };

  const handleDeleteInstalacion = (id: number) => {
    if (confirm(t("locationsSectors.confirmDeleteInstallation"))) {
      deleteInstalacionMutation.mutate(id);
    }
  };

  const handleCreateTemplate = () => {
    setSelectedTemplate(null);
    setTemplateForm({ name: "", description: "", items: [{ name: "", asset_type_id: null, model: "", brand: "", order: 0 }] });
    setShowTemplateModal(true);
  };

  const handleEditTemplate = (template: InstalacionTemplate) => {
    setSelectedTemplate(template);
    setTemplateForm({
      name: template.name,
      description: template.description || "",
      items: template.items.map((it) => ({
        name: it.name,
        asset_type_id: it.asset_type_id,
        model: it.model || "",
        brand: it.brand || "",
        order: it.order,
      })),
    });
    setShowTemplateModal(true);
  };

  const handleDeleteTemplate = (id: number) => {
    if (confirm("¿Eliminar esta plantilla?")) {
      deleteTemplateMutation.mutate(id);
    }
  };

  const addTemplateItem = () => {
    setTemplateForm({
      ...templateForm,
      items: [...templateForm.items, { name: "", asset_type_id: null, model: "", brand: "", order: templateForm.items.length }],
    });
  };

  const removeTemplateItem = (index: number) => {
    setTemplateForm({ ...templateForm, items: templateForm.items.filter((_, i) => i !== index) });
  };

  const updateTemplateItem = (index: number, patch: Partial<InstalacionTemplateItemCreate>) => {
    setTemplateForm({
      ...templateForm,
      items: templateForm.items.map((it, i) => (i === index ? { ...it, ...patch } : it)),
    });
  };

  const handleOpenApplyTemplate = (instalacion: Instalacion) => {
    setApplyingInstalacion(instalacion);
    setApplyForm({ template_id: null, subnet_id: null });
    setApplyStep("select");
    setApplyItems([]);
    setAvailableFreeIps([]);
    setApplyResult(null);
    setShowApplyModal(true);
  };

  const handlePrepareApplyItems = async () => {
    const template = templates?.find((t) => t.id === applyForm.template_id);
    if (!template || !applyForm.subnet_id || !applyingInstalacion) return;
    setApplyItemsLoading(true);
    try {
      const sortedItems = [...template.items].sort((a, b) => a.order - b.order);
      const freeIps = await subnetService.getFreeIPs(applyForm.subnet_id, 0);
      const freeIpList = freeIps.map((f) => f.ip);
      const instalacionName = applyingInstalacion.name.trim();
      setAvailableFreeIps(freeIpList);
      setApplyItems(
        sortedItems.map((item, i) => ({
          item_id: item.id,
          item_label: item.name,
          device_name: `${instalacionName}-${item.name.trim()}`,
          ip_address: freeIpList[i] || "",
          ip_mode: "select" as const,
        }))
      );
      setApplyStep("review");
    } finally {
      setApplyItemsLoading(false);
    }
  };

  if (locationsLoading || sectorsLoading || instalacionesLoading) {
    return <div className="min-h-screen flex items-center justify-center">{t("common.loading")}</div>;
  }

  return (
    <div className="min-h-screen bg-background">
      <div className="container mx-auto p-6">
        <div className="flex justify-between items-center mb-6">
          <div className="flex items-center gap-3">
            <MapPin className="h-8 w-8" />
            <h1 className="text-3xl font-bold">{t("locationsSectors.title")}</h1>
          </div>
          <TableStyleSelector value={tableStyle} onChange={setTableStyle} />
        </div>

        <Tabs defaultValue="locations" className="space-y-6">
          <TabsList>
            <TabsTrigger value="locations" className="flex items-center gap-2">
              <MapPin className="h-4 w-4" />
              Ubicaciones
            </TabsTrigger>
            <TabsTrigger value="sectors" className="flex items-center gap-2">
              <Building className="h-4 w-4" />
              Locaciones
            </TabsTrigger>
            <TabsTrigger value="instalaciones" className="flex items-center gap-2">
              <Warehouse className="h-4 w-4" />
              Instalaciones
            </TabsTrigger>
            <TabsTrigger value="templates" className="flex items-center gap-2">
              <LayoutTemplate className="h-4 w-4" />
              Plantillas
            </TabsTrigger>
          </TabsList>

          <TabsContent value="locations">
            <Card>
              <CardHeader>
                <div className="flex justify-between items-center">
                  <div>
                    <CardTitle>Ubicaciones</CardTitle>
                    <CardDescription>
                      Gestione las ubicaciones físicas donde se encuentran los dispositivos.
                    </CardDescription>
                  </div>
                  <div className="flex gap-2">
                    <FilterButton count={locationList.activeCount} onClick={locationList.toggleFilters} />
                    {can("location_manage") && (
                    <Button onClick={handleCreateLocation}>
                      <Plus className="mr-2 h-4 w-4" />
                      Agregar Ubicación
                    </Button>
                    )}
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                <FilterPanel list={locationList} />
                <div className="border rounded-md overflow-hidden">
                <Table className={tableStyles[tableStyle].tableClass}>
                  <TableHeader>
                    <TableRow>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Nombre</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Descripción</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Locaciones</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Creada</TableHead>
                      <TableHead className={`text-right ${tableStyles[tableStyle].cellClass}`}>Acciones</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {locationList.pagination.rows.map((location) => (
                      <TableRow key={location.id} className={tableStyles[tableStyle].rowClass}>
                        <TableCell className={`font-medium ${tableStyles[tableStyle].cellClass}`}>{location.name}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{location.description || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>
                          {sectors?.filter(s => s.location_id === location.id).length || 0}
                        </TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{location.created_at ? new Date(location.created_at).toLocaleDateString() : "-"}</TableCell>
                        <TableCell className={`text-right ${tableStyles[tableStyle].cellClass}`}>
                          <div className="flex gap-2 justify-end">
                            {can("location_manage") && (
                            <Button size="sm" variant="outline" onClick={() => handleEditLocation(location)}>
                              <Edit className="h-3 w-3" />
                            </Button>
                            )}
                            {can("location_manage") && (
                            <Button size="sm" variant="destructive" onClick={() => handleDeleteLocation(location.id)}>
                              <Trash2 className="h-3 w-3" />
                            </Button>
                            )}
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                </div>
                <NoMatches list={locationList} />
                <ListPagination pagination={locationList.pagination} />
                {locations?.length === 0 && (
                  <div className="text-center py-12">
                    <MapPin className="h-12 w-12 mx-auto mb-4 text-muted-foreground" />
                    <p className="text-muted-foreground">No hay ubicaciones registradas.</p>
                    {can("location_manage") && (
                    <Button className="mt-4" onClick={handleCreateLocation}>
                      <Plus className="mr-2 h-4 w-4" />
                      Agregar Primera Ubicación
                    </Button>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="sectors">
            <Card>
              <CardHeader>
                <div className="flex justify-between items-center">
                  <div>
                    <CardTitle>Locaciones</CardTitle>
                    <CardDescription>
                      Gestione las locaciones dentro de cada ubicación.
                    </CardDescription>
                  </div>
                  <div className="flex gap-2">
                    {can("location_manage") && <BulkEditButton selection={sectorSelection} />}
                    <FilterButton count={sectorList.activeCount} onClick={sectorList.toggleFilters} />
                    {can("location_manage") && (
                    <Button onClick={handleCreateSector}>
                      <Plus className="mr-2 h-4 w-4" />
                      Agregar Locación
                    </Button>
                    )}
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                <FilterPanel list={sectorList} />
                <BulkSelectionBar selection={sectorSelection} onEdit={() => setBulkTarget("sectors")} />
                <div className="border rounded-md overflow-hidden">
                <Table className={tableStyles[tableStyle].tableClass}>
                  <TableHeader>
                    <TableRow>
                      {sectorSelection.selectionMode && (
                        <TableHead className={tableStyles[tableStyle].cellClass}>
                          <Checkbox
                            checked={sectorSelection.allSelected(sectorList.filtered.map((r) => r.id))}
                            onCheckedChange={() => sectorSelection.toggleAll(sectorList.filtered.map((r) => r.id))}
                            aria-label="Seleccionar todas"
                          />
                        </TableHead>
                      )}
                      <TableHead className={tableStyles[tableStyle].cellClass}>Nombre</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Ubicación</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Descripción</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Instalaciones</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Creada</TableHead>
                      <TableHead className={`text-right ${tableStyles[tableStyle].cellClass}`}>Acciones</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {sectorList.pagination.rows.map((sector) => (
                      <TableRow key={sector.id} className={tableStyles[tableStyle].rowClass}>
                        {sectorSelection.selectionMode && (
                          <TableCell className={tableStyles[tableStyle].cellClass}>
                            <Checkbox
                              checked={sectorSelection.selectedIds.has(sector.id)}
                              onCheckedChange={() => sectorSelection.toggle(sector.id)}
                              aria-label={`Seleccionar ${sector.name}`}
                            />
                          </TableCell>
                        )}
                        <TableCell className={`font-medium ${tableStyles[tableStyle].cellClass}`}>{sector.name}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{sector.location_name || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{sector.description || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>
                          {instalaciones?.filter(i => i.locacion_id === sector.id).length || 0}
                        </TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{sector.created_at ? new Date(sector.created_at).toLocaleDateString() : "-"}</TableCell>
                        <TableCell className={`text-right ${tableStyles[tableStyle].cellClass}`}>
                          <div className="flex gap-2 justify-end">
                            {can("location_manage") && (
                            <Button size="sm" variant="outline" onClick={() => handleEditSector(sector)}>
                              <Edit className="h-3 w-3" />
                            </Button>
                            )}
                            {can("location_manage") && (
                            <Button size="sm" variant="destructive" onClick={() => handleDeleteSector(sector.id)}>
                              <Trash2 className="h-3 w-3" />
                            </Button>
                            )}
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                </div>
                <NoMatches list={sectorList} />
                <ListPagination pagination={sectorList.pagination} />
                {sectors?.length === 0 && (
                  <div className="text-center py-12">
                    <Building className="h-12 w-12 mx-auto mb-4 text-muted-foreground" />
                    <p className="text-muted-foreground">No hay locaciones registradas.</p>
                    <p className="text-sm text-muted-foreground mb-4">
                      Primero debe crear ubicaciones para poder agregar locaciones.
                    </p>
                    {can("location_manage") && (
                    <Button className="mt-4" onClick={handleCreateSector}>
                      <Plus className="mr-2 h-4 w-4" />
                      Agregar Primera Locación
                    </Button>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="instalaciones">
            <Card>
              <CardHeader>
                <div className="flex justify-between items-center">
                  <div>
                    <CardTitle>Instalaciones</CardTitle>
                    <CardDescription>
                      Gestione las instalaciones dentro de cada locación.
                    </CardDescription>
                  </div>
                  <div className="flex gap-2">
                    {can("location_manage") && <BulkEditButton selection={instalacionSelection} />}
                    <FilterButton count={instalacionList.activeCount} onClick={instalacionList.toggleFilters} />
                    {can("location_manage") && (
                    <Button onClick={handleCreateInstalacion}>
                      <Plus className="mr-2 h-4 w-4" />
                      Agregar Instalación
                    </Button>
                    )}
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                <FilterPanel list={instalacionList} />
                <BulkSelectionBar selection={instalacionSelection} onEdit={() => setBulkTarget("instalaciones")} />
                <div className="border rounded-md overflow-hidden">
                <Table className={tableStyles[tableStyle].tableClass}>
                  <TableHeader>
                    <TableRow>
                      {instalacionSelection.selectionMode && (
                        <TableHead className={tableStyles[tableStyle].cellClass}>
                          <Checkbox
                            checked={instalacionSelection.allSelected(instalacionList.filtered.map((r) => r.id))}
                            onCheckedChange={() => instalacionSelection.toggleAll(instalacionList.filtered.map((r) => r.id))}
                            aria-label="Seleccionar todas"
                          />
                        </TableHead>
                      )}
                      <TableHead className={tableStyles[tableStyle].cellClass}>Nombre</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Locación</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Descripción</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Creada</TableHead>
                      <TableHead className={`text-right ${tableStyles[tableStyle].cellClass}`}>Acciones</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {instalacionList.pagination.rows.map((instalacion) => (
                      <TableRow key={instalacion.id} className={tableStyles[tableStyle].rowClass}>
                        {instalacionSelection.selectionMode && (
                          <TableCell className={tableStyles[tableStyle].cellClass}>
                            <Checkbox
                              checked={instalacionSelection.selectedIds.has(instalacion.id)}
                              onCheckedChange={() => instalacionSelection.toggle(instalacion.id)}
                              aria-label={`Seleccionar ${instalacion.name}`}
                            />
                          </TableCell>
                        )}
                        <TableCell className={`font-medium ${tableStyles[tableStyle].cellClass}`}>{instalacion.name}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{instalacion.locacion_name || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{instalacion.description || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{instalacion.created_at ? new Date(instalacion.created_at).toLocaleDateString() : "-"}</TableCell>
                        <TableCell className={`text-right ${tableStyles[tableStyle].cellClass}`}>
                          <div className="flex gap-2 justify-end">
                            {can("device_create") && (
                            <Button size="sm" variant="outline" title="Aplicar plantilla" onClick={() => handleOpenApplyTemplate(instalacion)}>
                              <Layers className="h-3 w-3" />
                            </Button>
                            )}
                            {can("location_manage") && (
                            <Button size="sm" variant="outline" onClick={() => handleEditInstalacion(instalacion)}>
                              <Edit className="h-3 w-3" />
                            </Button>
                            )}
                            {can("location_manage") && (
                            <Button size="sm" variant="destructive" onClick={() => handleDeleteInstalacion(instalacion.id)}>
                              <Trash2 className="h-3 w-3" />
                            </Button>
                            )}
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                </div>
                <NoMatches list={instalacionList} />
                <ListPagination pagination={instalacionList.pagination} />
                {instalaciones?.length === 0 && (
                  <div className="text-center py-12">
                    <Warehouse className="h-12 w-12 mx-auto mb-4 text-muted-foreground" />
                    <p className="text-muted-foreground">No hay instalaciones registradas.</p>
                    <p className="text-sm text-muted-foreground mb-4">
                      Primero debe crear locaciones para poder agregar instalaciones.
                    </p>
                    {can("location_manage") && (
                    <Button className="mt-4" onClick={handleCreateInstalacion}>
                      <Plus className="mr-2 h-4 w-4" />
                      Agregar Primera Instalación
                    </Button>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="templates">
            <Card>
              <CardHeader>
                <div className="flex justify-between items-center">
                  <div>
                    <CardTitle>Plantillas de Instalación</CardTitle>
                    <CardDescription>
                      Defina el &quot;kit&quot; de equipos típico de una instalación (ej. un tablero de PAD) para crearlos todos de una vez, con IP asignada automáticamente.
                    </CardDescription>
                  </div>
                  {can("location_manage") && (
                  <Button onClick={handleCreateTemplate}>
                    <Plus className="mr-2 h-4 w-4" />
                    Agregar Plantilla
                  </Button>
                  )}
                </div>
              </CardHeader>
              <CardContent>
                {templatesLoading ? (
                  <div className="text-center py-12 text-muted-foreground">{t("common.loading")}</div>
                ) : (
                  <div className="border rounded-md overflow-hidden">
                    <Table className={tableStyles[tableStyle].tableClass}>
                      <TableHeader>
                        <TableRow>
                          <TableHead className={tableStyles[tableStyle].cellClass}>Nombre</TableHead>
                          <TableHead className={tableStyles[tableStyle].cellClass}>Descripción</TableHead>
                          <TableHead className={tableStyles[tableStyle].cellClass}>Equipos</TableHead>
                          <TableHead className={`text-right ${tableStyles[tableStyle].cellClass}`}>Acciones</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {templates?.map((template) => (
                          <TableRow key={template.id} className={tableStyles[tableStyle].rowClass}>
                            <TableCell className={`font-medium ${tableStyles[tableStyle].cellClass}`}>{template.name}</TableCell>
                            <TableCell className={tableStyles[tableStyle].cellClass}>{template.description || "-"}</TableCell>
                            <TableCell className={tableStyles[tableStyle].cellClass}>
                              {template.items.map((it) => it.name).join(", ") || "-"}
                            </TableCell>
                            <TableCell className={`text-right ${tableStyles[tableStyle].cellClass}`}>
                              <div className="flex gap-2 justify-end">
                                {can("location_manage") && (
                                <Button size="sm" variant="outline" onClick={() => handleEditTemplate(template)}>
                                  <Edit className="h-3 w-3" />
                                </Button>
                                )}
                                {can("location_manage") && (
                                <Button size="sm" variant="destructive" onClick={() => handleDeleteTemplate(template.id)}>
                                  <Trash2 className="h-3 w-3" />
                                </Button>
                                )}
                              </div>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
                {templates?.length === 0 && !templatesLoading && (
                  <div className="text-center py-12">
                    <LayoutTemplate className="h-12 w-12 mx-auto mb-4 text-muted-foreground" />
                    <p className="text-muted-foreground">No hay plantillas registradas.</p>
                    {can("location_manage") && (
                    <Button className="mt-4" onClick={handleCreateTemplate}>
                      <Plus className="mr-2 h-4 w-4" />
                      Agregar Primera Plantilla
                    </Button>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>

        {bulkTarget === "sectors" && (
          <BulkEditDialog
            singular="locación"
            plural="locaciones"
            rows={(sectors || []).filter((s) => sectorSelection.selectedIds.has(s.id))}
            parent={{
              label: "Ubicación",
              options: locationOptions,
              hint: "Los dispositivos de estas locaciones pasan a la nueva ubicación.",
            }}
            onApply={applySectorBulk}
            onClose={closeBulkEdit}
          />
        )}
        {bulkTarget === "instalaciones" && (
          <BulkEditDialog
            singular="instalación"
            plural="instalaciones"
            rows={(instalaciones || []).filter((i) => instalacionSelection.selectedIds.has(i.id))}
            parent={{
              label: "Locación",
              options: (sectors || []).map((s) => ({
                value: s.id.toString(),
                label: s.location_name ? `${s.name} (${s.location_name})` : s.name,
              })),
              hint: "Los dispositivos de estas instalaciones pasan a la nueva locación y su ubicación.",
            }}
            onApply={applyInstalacionBulk}
            onClose={closeBulkEdit}
          />
        )}

        {/* Location Modal */}
        {showLocationModal && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">
                {selectedLocation ? "Editar Ubicación" : "Nueva Ubicación"}
              </h2>
              <form onSubmit={(e) => {
                e.preventDefault();
                if (selectedLocation) {
                  updateLocationMutation.mutate({
                    id: selectedLocation.id,
                    location: locationForm,
                  });
                } else {
                  createLocationMutation.mutate(locationForm);
                }
              }} className="space-y-4">
                <div>
                  <label className="text-sm font-medium">Nombre *</label>
                  <Input
                    value={locationForm.name}
                    onChange={(e) => setLocationForm({ ...locationForm, name: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Descripción</label>
                  <Input
                    value={locationForm.description || ""}
                    onChange={(e) => setLocationForm({ ...locationForm, description: e.target.value })}
                  />
                </div>
                <div className="flex gap-2 justify-end">
                  <Button type="button" variant="outline" onClick={() => setShowLocationModal(false)}>
                    Cancelar
                  </Button>
                  <Button type="submit" disabled={createLocationMutation.isPending || updateLocationMutation.isPending}>
                    {createLocationMutation.isPending || updateLocationMutation.isPending ? "Guardando..." : "Guardar"}
                  </Button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Sector Modal (Locación) */}
        {showSectorModal && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">
                {selectedSector ? "Editar Locación" : "Nueva Locación"}
              </h2>
              <form onSubmit={(e) => {
                e.preventDefault();
                if (selectedSector) {
                  updateSectorMutation.mutate({
                    id: selectedSector.id,
                    sector: sectorForm,
                  });
                } else {
                  createSectorMutation.mutate(sectorForm);
                }
              }} className="space-y-4">
                <div>
                  <label className="text-sm font-medium">Nombre *</label>
                  <Input
                    value={sectorForm.name}
                    onChange={(e) => setSectorForm({ ...sectorForm, name: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Ubicación *</label>
                  <Combobox
                    value={sectorForm.location_id?.toString() || ""}
                    onValueChange={(value) => setSectorForm({ ...sectorForm, location_id: value ? parseInt(value) : null })}
                    options={(locations || []).map((location) => ({ value: location.id.toString(), label: location.name }))}
                    placeholder="Seleccionar ubicación"
                    searchPlaceholder="Buscar ubicación..."
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Descripción</label>
                  <Input
                    value={sectorForm.description || ""}
                    onChange={(e) => setSectorForm({ ...sectorForm, description: e.target.value })}
                  />
                </div>
                <div className="flex gap-2 justify-end">
                  <Button type="button" variant="outline" onClick={() => setShowSectorModal(false)}>
                    Cancelar
                  </Button>
                  <Button type="submit" disabled={createSectorMutation.isPending || updateSectorMutation.isPending}>
                    {createSectorMutation.isPending || updateSectorMutation.isPending ? "Guardando..." : "Guardar"}
                  </Button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Instalacion Modal */}
        {showInstalacionModal && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">
                {selectedInstalacion ? "Editar Instalación" : "Nueva Instalación"}
              </h2>
              <form onSubmit={(e) => {
                e.preventDefault();
                if (selectedInstalacion) {
                  updateInstalacionMutation.mutate({
                    id: selectedInstalacion.id,
                    instalacion: instalacionForm,
                  });
                } else {
                  createInstalacionMutation.mutate(instalacionForm);
                }
              }} className="space-y-4">
                <div>
                  <label className="text-sm font-medium">Nombre *</label>
                  <Input
                    value={instalacionForm.name}
                    onChange={(e) => setInstalacionForm({ ...instalacionForm, name: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Locación *</label>
                  <Combobox
                    value={instalacionForm.locacion_id?.toString() || ""}
                    onValueChange={(value) => setInstalacionForm({ ...instalacionForm, locacion_id: value ? parseInt(value) : null })}
                    options={(sectors || []).map((sector) => ({ value: sector.id.toString(), label: `${sector.name}${sector.location_name ? ` (${sector.location_name})` : ""}` }))}
                    placeholder="Seleccionar locación"
                    searchPlaceholder="Buscar locación..."
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Descripción</label>
                  <Input
                    value={instalacionForm.description || ""}
                    onChange={(e) => setInstalacionForm({ ...instalacionForm, description: e.target.value })}
                  />
                </div>
                <div className="flex gap-2 justify-end">
                  <Button type="button" variant="outline" onClick={() => setShowInstalacionModal(false)}>
                    Cancelar
                  </Button>
                  <Button type="submit" disabled={createInstalacionMutation.isPending || updateInstalacionMutation.isPending}>
                    {createInstalacionMutation.isPending || updateInstalacionMutation.isPending ? "Guardando..." : "Guardar"}
                  </Button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Template Modal */}
        {showTemplateModal && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-2xl w-full max-h-[90vh] overflow-y-auto">
              <h2 className="text-xl font-bold mb-4">
                {selectedTemplate ? "Editar Plantilla" : "Nueva Plantilla"}
              </h2>
              <form onSubmit={(e) => {
                e.preventDefault();
                if (selectedTemplate) {
                  updateTemplateMutation.mutate({ id: selectedTemplate.id, template: templateForm });
                } else {
                  createTemplateMutation.mutate(templateForm);
                }
              }} className="space-y-4">
                <div>
                  <label className="text-sm font-medium">Nombre *</label>
                  <Input
                    value={templateForm.name}
                    onChange={(e) => setTemplateForm({ ...templateForm, name: e.target.value })}
                    placeholder="Tablero PAD estándar"
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Descripción</label>
                  <Input
                    value={templateForm.description || ""}
                    onChange={(e) => setTemplateForm({ ...templateForm, description: e.target.value })}
                  />
                </div>

                <div>
                  <div className="flex items-center justify-between mb-2">
                    <label className="text-sm font-medium">Equipos de la plantilla</label>
                    <Button type="button" size="sm" variant="outline" onClick={addTemplateItem}>
                      <Plus className="h-3 w-3 mr-1" />
                      Agregar equipo
                    </Button>
                  </div>
                  <div className="space-y-2">
                    {templateForm.items.map((item, index) => (
                      <div key={index} className="flex gap-2 items-start border rounded-md p-2">
                        <div className="flex-1 grid grid-cols-2 gap-2">
                          <Input
                            placeholder="Nombre (ej. PLC)"
                            value={item.name}
                            onChange={(e) => updateTemplateItem(index, { name: e.target.value })}
                            required
                          />
                          <Combobox
                            value={item.asset_type_id?.toString() || ""}
                            onValueChange={(v) => updateTemplateItem(index, { asset_type_id: v ? parseInt(v) : null })}
                            options={(assetTypes || []).map((at) => ({ value: at.id.toString(), label: at.name }))}
                            placeholder="Tipo de activo"
                            searchPlaceholder="Buscar tipo..."
                          />
                          <Input
                            placeholder="Marca"
                            value={item.brand || ""}
                            onChange={(e) => updateTemplateItem(index, { brand: e.target.value })}
                          />
                          <Input
                            placeholder="Modelo"
                            value={item.model || ""}
                            onChange={(e) => updateTemplateItem(index, { model: e.target.value })}
                          />
                        </div>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          onClick={() => removeTemplateItem(index)}
                          title="Quitar equipo"
                        >
                          <X className="h-4 w-4" />
                        </Button>
                      </div>
                    ))}
                    {templateForm.items.length === 0 && (
                      <p className="text-sm text-muted-foreground">Agregue al menos un equipo a la plantilla.</p>
                    )}
                  </div>
                </div>

                <div className="flex gap-2 justify-end">
                  <Button type="button" variant="outline" onClick={() => setShowTemplateModal(false)}>
                    Cancelar
                  </Button>
                  <Button
                    type="submit"
                    disabled={createTemplateMutation.isPending || updateTemplateMutation.isPending || templateForm.items.length === 0}
                  >
                    {createTemplateMutation.isPending || updateTemplateMutation.isPending ? "Guardando..." : "Guardar"}
                  </Button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Apply Template Modal */}
        {showApplyModal && applyingInstalacion && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-lg w-full">
              <h2 className="text-xl font-bold mb-1">Aplicar Plantilla</h2>
              <p className="text-sm text-muted-foreground mb-4">
                Instalación: <span className="font-medium">{applyingInstalacion.name}</span>
              </p>

              {applyResult ? (
                <div className="space-y-4">
                  <p className="text-sm">Se crearon {applyResult.created.length} equipos:</p>
                  <div className="border rounded-md divide-y">
                    {applyResult.created.map((item) => (
                      <div key={item.device_id} className="flex justify-between px-3 py-2 text-sm">
                        <span>{item.device_name}</span>
                        <span className="text-muted-foreground">{item.ip_address}</span>
                      </div>
                    ))}
                  </div>
                  <div className="flex justify-end">
                    <Button onClick={() => { setShowApplyModal(false); setApplyingInstalacion(null); setApplyResult(null); }}>
                      Cerrar
                    </Button>
                  </div>
                </div>
              ) : applyStep === "select" ? (
                <form onSubmit={(e) => {
                  e.preventDefault();
                  handlePrepareApplyItems();
                }} className="space-y-4">
                  <div>
                    <label className="text-sm font-medium">Plantilla *</label>
                    <Combobox
                      value={applyForm.template_id?.toString() || ""}
                      onValueChange={(v) => setApplyForm({ ...applyForm, template_id: v ? parseInt(v) : null })}
                      options={(templates || []).map((template) => ({ value: template.id.toString(), label: `${template.name} (${template.items.length} equipos)` }))}
                      placeholder="Seleccionar plantilla"
                      searchPlaceholder="Buscar plantilla..."
                    />
                  </div>
                  <div>
                    <label className="text-sm font-medium">Subred (de donde se toman las IPs) *</label>
                    <Combobox
                      value={applyForm.subnet_id?.toString() || ""}
                      onValueChange={(v) => setApplyForm({ ...applyForm, subnet_id: v ? parseInt(v) : null })}
                      options={(subnets || []).map((subnet) => ({ value: subnet.id.toString(), label: `${subnet.name} (${subnet.subnet})` }))}
                      placeholder="Seleccionar subred"
                      searchPlaceholder="Buscar subred..."
                    />
                  </div>
                  <div className="flex gap-2 justify-end">
                    <Button type="button" variant="outline" onClick={() => { setShowApplyModal(false); setApplyingInstalacion(null); }}>
                      Cancelar
                    </Button>
                    <Button type="submit" disabled={applyItemsLoading || !applyForm.template_id || !applyForm.subnet_id}>
                      {applyItemsLoading ? "Cargando IPs..." : "Siguiente"}
                    </Button>
                  </div>
                </form>
              ) : (
                <form onSubmit={(e) => {
                  e.preventDefault();
                  applyTemplateMutation.mutate();
                }} className="space-y-4">
                  <p className="text-sm text-muted-foreground">
                    Revisá y, si hace falta, cambiá la IP que se le va a asignar a cada equipo antes de crearlos.
                  </p>
                  <div className="space-y-2">
                    {applyItems.map((item, index) => {
                      const otherSelectedIps = new Set(
                        applyItems.filter((_, i) => i !== index).map((it) => it.ip_address)
                      );
                      const selectableIps = availableFreeIps.filter(
                        (ip) => ip === item.ip_address || !otherSelectedIps.has(ip)
                      );
                      return (
                        <div key={item.item_id} className="flex items-center gap-2 border rounded-md p-2">
                          <span className="text-xs text-muted-foreground w-20 shrink-0">{item.item_label}</span>
                          <Input
                            className="flex-1"
                            value={item.device_name}
                            onChange={(e) =>
                              setApplyItems(applyItems.map((it, i) => (i === index ? { ...it, device_name: e.target.value } : it)))
                            }
                            placeholder="Nombre del equipo"
                            required
                          />
                          <div className="w-44">
                            {item.ip_mode === "select" ? (
                              <Combobox
                                value={item.ip_address}
                                onValueChange={(v) =>
                                  setApplyItems(applyItems.map((it, i) => (i === index ? { ...it, ip_address: v } : it)))
                                }
                                options={selectableIps.map((ip) => ({ value: ip, label: ip }))}
                                placeholder="IP libre"
                                searchPlaceholder="Buscar IP..."
                              />
                            ) : (
                              <Input
                                value={item.ip_address}
                                onChange={(e) =>
                                  setApplyItems(applyItems.map((it, i) => (i === index ? { ...it, ip_address: e.target.value } : it)))
                                }
                                placeholder="IP manual"
                                required
                              />
                            )}
                            <button
                              type="button"
                              className="text-xs text-muted-foreground underline mt-1"
                              onClick={() =>
                                setApplyItems(
                                  applyItems.map((it, i) =>
                                    i === index ? { ...it, ip_mode: it.ip_mode === "select" ? "manual" : "select" } : it
                                  )
                                )
                              }
                            >
                              {item.ip_mode === "select" ? "Ingresar manualmente" : "Elegir de la lista"}
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                  {applyTemplateMutation.isError && (
                    <p className="text-sm text-destructive">
                      {(applyTemplateMutation.error as { response?: { data?: { detail?: string } } })?.response?.data?.detail || "No se pudo aplicar la plantilla."}
                    </p>
                  )}
                  <div className="flex gap-2 justify-end">
                    <Button type="button" variant="outline" onClick={() => setApplyStep("select")}>
                      Atrás
                    </Button>
                    <Button
                      type="submit"
                      disabled={applyTemplateMutation.isPending || applyItems.some((it) => !it.ip_address.trim() || !it.device_name.trim())}
                    >
                      {applyTemplateMutation.isPending ? "Aplicando..." : "Aplicar"}
                    </Button>
                  </div>
                </form>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
