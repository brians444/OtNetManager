"use client";

import { useMemo, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { switchService, vlanService, locationService, subnetService, deviceService } from "@/lib/services";
import { Switch, SwitchCreate, SwitchUpdate, Vlan, VlanCreate, VlanUpdate, SwitchPort, SwitchPortCreate, SwitchPortUpdate } from "@/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Combobox } from "@/components/ui/combobox";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { TableStyleSelector, tableStyles, useTableStyle } from "@/components/ui/table-style-selector";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Plus, Edit, Trash2, Cable, Network, Plug } from "lucide-react";
import { useTranslation } from "@/i18n/i18n-provider";
import { FilterButton, FilterPanel, ListPagination, NoMatches } from "@/components/list-filters";
import { useListFilters, type FilterField } from "@/lib/list-filters";

export default function SwitchesVlansPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  // Modal states
  const [showSwitchModal, setShowSwitchModal] = useState(false);
  const [showVlanModal, setShowVlanModal] = useState(false);
  const [showPortModal, setShowPortModal] = useState(false);

  // Selected items for editing
  const [selectedSwitch, setSelectedSwitch] = useState<Switch | null>(null);
  const [selectedVlan, setSelectedVlan] = useState<Vlan | null>(null);
  const [selectedPort, setSelectedPort] = useState<SwitchPort | null>(null);

  // Form states
  const [switchForm, setSwitchForm] = useState<SwitchCreate>({ name: "", ip_address: "", model: "", location_id: null, description: "" });
  const [vlanForm, setVlanForm] = useState<VlanCreate>({ vlan_number: 1, name: "", subnet_id: null, description: "" });
  const [portForm, setPortForm] = useState<SwitchPortCreate & { switch_id?: number }>({ port_number: "", vlan_id: null, interface_id: null, description: "" });

  // Table style
  const { tableStyle, setTableStyle } = useTableStyle();

  // Queries
  const { data: switches, isLoading: switchesLoading } = useQuery({
    queryKey: ["switches"],
    queryFn: () => switchService.getSwitches(),
  });

  const { data: vlans, isLoading: vlansLoading } = useQuery({
    queryKey: ["vlans"],
    queryFn: () => vlanService.getVlans(),
  });

  const { data: locations } = useQuery({
    queryKey: ["locations"],
    queryFn: () => locationService.getLocations(),
  });

  const { data: subnets } = useQuery({
    queryKey: ["subnets"],
    queryFn: () => subnetService.getSubnets(),
  });

  const { data: devices } = useQuery({
    queryKey: ["devices"],
    queryFn: () => deviceService.getDevices(),
  });

  // All ports from all switches for the Ports tab
  const { data: allPorts, isLoading: portsLoading } = useQuery({
    queryKey: ["switch-ports-all"],
    queryFn: async () => {
      if (!switches || switches.length === 0) return [];
      const portArrays = await Promise.all(
        switches.map(sw => switchService.getSwitchPorts(sw.id))
      );
      return portArrays.flat();
    },
    enabled: !!switches && switches.length > 0,
  });

  // Filtros y paginacion de cada pestana
  const switchFilterFields = useMemo<FilterField<Switch>[]>(() => [
    { key: "name", label: "Nombre", type: "text", value: (s) => s.name },
    { key: "ip", label: "IP", type: "text", value: (s) => s.ip_address },
    { key: "model", label: "Modelo", type: "text", value: (s) => s.model },
    {
      key: "location", label: "Ubicación", type: "select", value: (s) => s.location_id,
      options: (locations || []).map((l) => ({ value: l.id.toString(), label: l.name })),
    },
  ], [locations]);
  const vlanFilterFields = useMemo<FilterField<Vlan>[]>(() => [
    { key: "number", label: "VLAN ID", type: "text", value: (v) => v.vlan_number },
    { key: "name", label: "Nombre", type: "text", value: (v) => v.name },
    {
      key: "subnet", label: "Subred", type: "select", value: (v) => v.subnet_id,
      options: (subnets || []).map((s) => ({ value: s.id.toString(), label: `${s.name} (${s.subnet})` })),
    },
    { key: "description", label: "Descripción", type: "text", value: (v) => v.description },
  ], [subnets]);
  const portFilterFields = useMemo<FilterField<SwitchPort>[]>(() => [
    {
      key: "switch", label: "Switch", type: "select", value: (p) => p.switch_id,
      options: (switches || []).map((s) => ({ value: s.id.toString(), label: s.name })),
    },
    { key: "port", label: "Puerto", type: "text", value: (p) => p.port_number },
    {
      key: "vlan", label: "VLAN", type: "select", value: (p) => p.vlan_id,
      options: (vlans || []).map((v) => ({ value: v.id.toString(), label: `VLAN ${v.vlan_number} - ${v.name}` })),
    },
    { key: "device", label: "Dispositivo", type: "text", value: (p) => p.device_name },
    { key: "description", label: "Descripción", type: "text", value: (p) => p.description },
  ], [switches, vlans]);
  const switchList = useListFilters(switches, switchFilterFields);
  const vlanList = useListFilters(vlans, vlanFilterFields);
  const portList = useListFilters(allPorts, portFilterFields);

  // Switch mutations
  const createSwitchMutation = useMutation({
    mutationFn: (data: SwitchCreate) => switchService.createSwitch(data),
    onSuccess: () => {
      setShowSwitchModal(false);
      setSelectedSwitch(null);
      setSwitchForm({ name: "", ip_address: "", model: "", location_id: null, description: "" });
      queryClient.invalidateQueries({ queryKey: ["switches"] });
    },
  });

  const updateSwitchMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: SwitchUpdate }) => switchService.updateSwitch(id, data),
    onSuccess: () => {
      setShowSwitchModal(false);
      setSelectedSwitch(null);
      setSwitchForm({ name: "", ip_address: "", model: "", location_id: null, description: "" });
      queryClient.invalidateQueries({ queryKey: ["switches"] });
      queryClient.invalidateQueries({ queryKey: ["switch-ports-all"] });
    },
  });

  const deleteSwitchMutation = useMutation({
    mutationFn: (id: number) => switchService.deleteSwitch(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["switches"] });
      queryClient.invalidateQueries({ queryKey: ["switch-ports-all"] });
    },
  });

  // VLAN mutations
  const createVlanMutation = useMutation({
    mutationFn: (data: VlanCreate) => vlanService.createVlan(data),
    onSuccess: () => {
      setShowVlanModal(false);
      setSelectedVlan(null);
      setVlanForm({ vlan_number: 1, name: "", subnet_id: null, description: "" });
      queryClient.invalidateQueries({ queryKey: ["vlans"] });
    },
  });

  const updateVlanMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: VlanUpdate }) => vlanService.updateVlan(id, data),
    onSuccess: () => {
      setShowVlanModal(false);
      setSelectedVlan(null);
      setVlanForm({ vlan_number: 1, name: "", subnet_id: null, description: "" });
      queryClient.invalidateQueries({ queryKey: ["vlans"] });
      queryClient.invalidateQueries({ queryKey: ["switch-ports-all"] });
    },
  });

  const deleteVlanMutation = useMutation({
    mutationFn: (id: number) => vlanService.deleteVlan(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["vlans"] });
      queryClient.invalidateQueries({ queryKey: ["switch-ports-all"] });
    },
  });

  // Port mutations
  const createPortMutation = useMutation({
    mutationFn: ({ switchId, data }: { switchId: number; data: SwitchPortCreate }) =>
      switchService.createSwitchPort(switchId, data),
    onSuccess: () => {
      setShowPortModal(false);
      setSelectedPort(null);
      setPortForm({ port_number: "", vlan_id: null, interface_id: null, description: "" });
      queryClient.invalidateQueries({ queryKey: ["switch-ports-all"] });
      queryClient.invalidateQueries({ queryKey: ["switches"] });
    },
  });

  const updatePortMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: SwitchPortUpdate }) =>
      switchService.updateSwitchPort(id, data),
    onSuccess: () => {
      setShowPortModal(false);
      setSelectedPort(null);
      setPortForm({ port_number: "", vlan_id: null, interface_id: null, description: "" });
      queryClient.invalidateQueries({ queryKey: ["switch-ports-all"] });
    },
  });

  const deletePortMutation = useMutation({
    mutationFn: (id: number) => switchService.deleteSwitchPort(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["switch-ports-all"] });
      queryClient.invalidateQueries({ queryKey: ["switches"] });
    },
  });

  // Handlers
  const handleCreateSwitch = () => {
    setSelectedSwitch(null);
    setSwitchForm({ name: "", ip_address: "", model: "", location_id: null, description: "" });
    setShowSwitchModal(true);
  };

  const handleEditSwitch = (sw: Switch) => {
    setSelectedSwitch(sw);
    setSwitchForm({
      name: sw.name,
      ip_address: sw.ip_address || "",
      model: sw.model || "",
      location_id: sw.location_id,
      description: sw.description || "",
    });
    setShowSwitchModal(true);
  };

  const handleDeleteSwitch = (id: number) => {
    if (confirm(t("switchesVlans.confirmDeleteSwitch"))) {
      deleteSwitchMutation.mutate(id);
    }
  };

  const handleCreateVlan = () => {
    setSelectedVlan(null);
    setVlanForm({ vlan_number: 1, name: "", subnet_id: null, description: "" });
    setShowVlanModal(true);
  };

  const handleEditVlan = (vlan: Vlan) => {
    setSelectedVlan(vlan);
    setVlanForm({
      vlan_number: vlan.vlan_number,
      name: vlan.name,
      subnet_id: vlan.subnet_id,
      description: vlan.description || "",
    });
    setShowVlanModal(true);
  };

  const handleDeleteVlan = (id: number) => {
    if (confirm(t("switchesVlans.confirmDeleteVlan"))) {
      deleteVlanMutation.mutate(id);
    }
  };

  const handleCreatePort = () => {
    setSelectedPort(null);
    setPortForm({ port_number: "", vlan_id: null, interface_id: null, description: "" });
    setShowPortModal(true);
  };

  const handleEditPort = (port: SwitchPort) => {
    setSelectedPort(port);
    setPortForm({
      port_number: port.port_number,
      vlan_id: port.vlan_id,
      interface_id: port.interface_id,
      description: port.description || "",
      switch_id: port.switch_id,
    });
    setShowPortModal(true);
  };

  const handleDeletePort = (id: number) => {
    if (confirm(t("switchesVlans.confirmDeletePort"))) {
      deletePortMutation.mutate(id);
    }
  };

  if (switchesLoading || vlansLoading) {
    return <div className="min-h-screen flex items-center justify-center">{t("common.loading")}</div>;
  }

  return (
    <div className="min-h-screen bg-background">
      <div className="container mx-auto p-6">
        <div className="flex justify-between items-center mb-6">
          <div className="flex items-center gap-3">
            <Cable className="h-8 w-8" />
            <h1 className="text-3xl font-bold">{t("switchesVlans.title")}</h1>
          </div>
          <TableStyleSelector value={tableStyle} onChange={setTableStyle} />
        </div>

        <Tabs defaultValue="switches" className="space-y-6">
          <TabsList>
            <TabsTrigger value="switches" className="flex items-center gap-2">
              <Cable className="h-4 w-4" />
              {t("switchesVlans.switches")}
            </TabsTrigger>
            <TabsTrigger value="vlans" className="flex items-center gap-2">
              <Network className="h-4 w-4" />
              {t("switchesVlans.vlans")}
            </TabsTrigger>
            <TabsTrigger value="ports" className="flex items-center gap-2">
              <Plug className="h-4 w-4" />
              {t("switchesVlans.ports")}
            </TabsTrigger>
          </TabsList>

          {/* ========== SWITCHES TAB ========== */}
          <TabsContent value="switches">
            <Card>
              <CardHeader>
                <div className="flex justify-between items-center">
                  <div>
                    <CardTitle>Switches</CardTitle>
                    <CardDescription>
                      Gestione los switches de red y sus puertos.
                    </CardDescription>
                  </div>
                  <div className="flex gap-2">
                    <FilterButton count={switchList.activeCount} onClick={switchList.toggleFilters} />
                    <Button onClick={handleCreateSwitch}>
                      <Plus className="mr-2 h-4 w-4" />
                      Agregar Switch
                    </Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                <FilterPanel list={switchList} />
                <div className="border rounded-md overflow-hidden">
                <Table className={tableStyles[tableStyle].tableClass}>
                  <TableHeader>
                    <TableRow>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Nombre</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>IP</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Modelo</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Ubicación</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Puertos</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Creado</TableHead>
                      <TableHead className={`text-right ${tableStyles[tableStyle].cellClass}`}>Acciones</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {switchList.pagination.rows.map((sw) => (
                      <TableRow key={sw.id} className={tableStyles[tableStyle].rowClass}>
                        <TableCell className={`font-medium ${tableStyles[tableStyle].cellClass}`}>{sw.name}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{sw.ip_address || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{sw.model || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{sw.location_name || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{sw.ports_count}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{sw.created_at ? new Date(sw.created_at).toLocaleDateString() : "-"}</TableCell>
                        <TableCell className={`text-right ${tableStyles[tableStyle].cellClass}`}>
                          <div className="flex gap-2 justify-end">
                            <Button size="sm" variant="outline" onClick={() => handleEditSwitch(sw)}>
                              <Edit className="h-3 w-3" />
                            </Button>
                            <Button size="sm" variant="destructive" onClick={() => handleDeleteSwitch(sw.id)}>
                              <Trash2 className="h-3 w-3" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                </div>
                <NoMatches list={switchList} />
                <ListPagination pagination={switchList.pagination} />
                {switches?.length === 0 && (
                  <div className="text-center py-12">
                    <Cable className="h-12 w-12 mx-auto mb-4 text-muted-foreground" />
                    <p className="text-muted-foreground">No hay switches registrados.</p>
                    <Button className="mt-4" onClick={handleCreateSwitch}>
                      <Plus className="mr-2 h-4 w-4" />
                      Agregar Primer Switch
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          {/* ========== VLANs TAB ========== */}
          <TabsContent value="vlans">
            <Card>
              <CardHeader>
                <div className="flex justify-between items-center">
                  <div>
                    <CardTitle>VLANs</CardTitle>
                    <CardDescription>
                      Gestione las VLANs de la red.
                    </CardDescription>
                  </div>
                  <div className="flex gap-2">
                    <FilterButton count={vlanList.activeCount} onClick={vlanList.toggleFilters} />
                    <Button onClick={handleCreateVlan}>
                      <Plus className="mr-2 h-4 w-4" />
                      Agregar VLAN
                    </Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                <FilterPanel list={vlanList} />
                <div className="border rounded-md overflow-hidden">
                <Table className={tableStyles[tableStyle].tableClass}>
                  <TableHeader>
                    <TableRow>
                      <TableHead className={tableStyles[tableStyle].cellClass}>VLAN ID</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Nombre</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Subred</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Descripción</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Creada</TableHead>
                      <TableHead className={`text-right ${tableStyles[tableStyle].cellClass}`}>Acciones</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {vlanList.pagination.rows.map((vlan) => (
                      <TableRow key={vlan.id} className={tableStyles[tableStyle].rowClass}>
                        <TableCell className={`font-medium ${tableStyles[tableStyle].cellClass}`}>{vlan.vlan_number}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{vlan.name}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{vlan.subnet_name || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{vlan.description || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{vlan.created_at ? new Date(vlan.created_at).toLocaleDateString() : "-"}</TableCell>
                        <TableCell className={`text-right ${tableStyles[tableStyle].cellClass}`}>
                          <div className="flex gap-2 justify-end">
                            <Button size="sm" variant="outline" onClick={() => handleEditVlan(vlan)}>
                              <Edit className="h-3 w-3" />
                            </Button>
                            <Button size="sm" variant="destructive" onClick={() => handleDeleteVlan(vlan.id)}>
                              <Trash2 className="h-3 w-3" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                </div>
                <NoMatches list={vlanList} />
                <ListPagination pagination={vlanList.pagination} />
                {vlans?.length === 0 && (
                  <div className="text-center py-12">
                    <Network className="h-12 w-12 mx-auto mb-4 text-muted-foreground" />
                    <p className="text-muted-foreground">No hay VLANs registradas.</p>
                    <Button className="mt-4" onClick={handleCreateVlan}>
                      <Plus className="mr-2 h-4 w-4" />
                      Agregar Primera VLAN
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          {/* ========== PORTS TAB ========== */}
          <TabsContent value="ports">
            <Card>
              <CardHeader>
                <div className="flex justify-between items-center">
                  <div>
                    <CardTitle>Puertos de Switch</CardTitle>
                    <CardDescription>
                      Gestione los puertos de switch, asigne VLANs y dispositivos.
                    </CardDescription>
                  </div>
                  <div className="flex gap-2">
                    <FilterButton count={portList.activeCount} onClick={portList.toggleFilters} />
                    <Button onClick={handleCreatePort} disabled={!switches || switches.length === 0}>
                      <Plus className="mr-2 h-4 w-4" />
                      Agregar Puerto
                    </Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                <FilterPanel list={portList} />
                <div className="border rounded-md overflow-hidden">
                <Table className={tableStyles[tableStyle].tableClass}>
                  <TableHeader>
                    <TableRow>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Switch</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Puerto</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>VLAN</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Dispositivo</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Descripción</TableHead>
                      <TableHead className={tableStyles[tableStyle].cellClass}>Creado</TableHead>
                      <TableHead className={`text-right ${tableStyles[tableStyle].cellClass}`}>Acciones</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {portList.pagination.rows.map((port) => (
                      <TableRow key={port.id} className={tableStyles[tableStyle].rowClass}>
                        <TableCell className={`font-medium ${tableStyles[tableStyle].cellClass}`}>{port.switch_name || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{port.port_number}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{port.vlan_name || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{port.device_name || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{port.description || "-"}</TableCell>
                        <TableCell className={tableStyles[tableStyle].cellClass}>{port.created_at ? new Date(port.created_at).toLocaleDateString() : "-"}</TableCell>
                        <TableCell className={`text-right ${tableStyles[tableStyle].cellClass}`}>
                          <div className="flex gap-2 justify-end">
                            <Button size="sm" variant="outline" onClick={() => handleEditPort(port)}>
                              <Edit className="h-3 w-3" />
                            </Button>
                            <Button size="sm" variant="destructive" onClick={() => handleDeletePort(port.id)}>
                              <Trash2 className="h-3 w-3" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                </div>
                <NoMatches list={portList} />
                <ListPagination pagination={portList.pagination} />
                {(!allPorts || allPorts.length === 0) && !portsLoading && (
                  <div className="text-center py-12">
                    <Plug className="h-12 w-12 mx-auto mb-4 text-muted-foreground" />
                    <p className="text-muted-foreground">No hay puertos registrados.</p>
                    {switches && switches.length > 0 ? (
                      <Button className="mt-4" onClick={handleCreatePort}>
                        <Plus className="mr-2 h-4 w-4" />
                        Agregar Primer Puerto
                      </Button>
                    ) : (
                      <p className="text-sm text-muted-foreground mt-2">
                        Primero debe crear un switch para agregar puertos.
                      </p>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>

        {/* ========== SWITCH MODAL ========== */}
        {showSwitchModal && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">
                {selectedSwitch ? "Editar Switch" : "Nuevo Switch"}
              </h2>
              <form onSubmit={(e) => {
                e.preventDefault();
                if (selectedSwitch) {
                  updateSwitchMutation.mutate({ id: selectedSwitch.id, data: switchForm });
                } else {
                  createSwitchMutation.mutate(switchForm);
                }
              }} className="space-y-4">
                <div>
                  <label className="text-sm font-medium">Nombre *</label>
                  <Input
                    value={switchForm.name}
                    onChange={(e) => setSwitchForm({ ...switchForm, name: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Dirección IP</label>
                  <Input
                    value={switchForm.ip_address || ""}
                    onChange={(e) => setSwitchForm({ ...switchForm, ip_address: e.target.value || null })}
                    placeholder="192.168.1.1"
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Modelo</label>
                  <Input
                    value={switchForm.model || ""}
                    onChange={(e) => setSwitchForm({ ...switchForm, model: e.target.value || null })}
                    placeholder="Cisco Catalyst 2960"
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Ubicación</label>
                  <Combobox
                    value={switchForm.location_id?.toString() || "none"}
                    onValueChange={(value) => setSwitchForm({ ...switchForm, location_id: value === "none" ? null : parseInt(value) })}
                    options={[{ value: "none", label: "Sin ubicación" }, ...(locations || []).map((loc) => ({ value: loc.id.toString(), label: loc.name }))]}
                    placeholder="Seleccionar ubicación"
                    searchPlaceholder="Buscar ubicación..."
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Descripción</label>
                  <Input
                    value={switchForm.description || ""}
                    onChange={(e) => setSwitchForm({ ...switchForm, description: e.target.value || null })}
                  />
                </div>
                <div className="flex gap-2 justify-end">
                  <Button type="button" variant="outline" onClick={() => setShowSwitchModal(false)}>
                    Cancelar
                  </Button>
                  <Button type="submit" disabled={createSwitchMutation.isPending || updateSwitchMutation.isPending}>
                    {createSwitchMutation.isPending || updateSwitchMutation.isPending ? "Guardando..." : "Guardar"}
                  </Button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* ========== VLAN MODAL ========== */}
        {showVlanModal && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">
                {selectedVlan ? "Editar VLAN" : "Nueva VLAN"}
              </h2>
              <form onSubmit={(e) => {
                e.preventDefault();
                if (selectedVlan) {
                  updateVlanMutation.mutate({ id: selectedVlan.id, data: vlanForm });
                } else {
                  createVlanMutation.mutate(vlanForm);
                }
              }} className="space-y-4">
                <div>
                  <label className="text-sm font-medium">VLAN ID *</label>
                  <Input
                    type="number"
                    min={1}
                    max={4094}
                    value={vlanForm.vlan_number}
                    onChange={(e) => setVlanForm({ ...vlanForm, vlan_number: parseInt(e.target.value) || 1 })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Nombre *</label>
                  <Input
                    value={vlanForm.name}
                    onChange={(e) => setVlanForm({ ...vlanForm, name: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Subred</label>
                  <Combobox
                    value={vlanForm.subnet_id?.toString() || "none"}
                    onValueChange={(value) => setVlanForm({ ...vlanForm, subnet_id: value === "none" ? null : parseInt(value) })}
                    options={[{ value: "none", label: "Sin subred" }, ...(subnets || []).map((subnet) => ({ value: subnet.id.toString(), label: `${subnet.name} (${subnet.subnet})` }))]}
                    placeholder="Seleccionar subred"
                    searchPlaceholder="Buscar subred..."
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Descripción</label>
                  <Input
                    value={vlanForm.description || ""}
                    onChange={(e) => setVlanForm({ ...vlanForm, description: e.target.value || null })}
                  />
                </div>
                <div className="flex gap-2 justify-end">
                  <Button type="button" variant="outline" onClick={() => setShowVlanModal(false)}>
                    Cancelar
                  </Button>
                  <Button type="submit" disabled={createVlanMutation.isPending || updateVlanMutation.isPending}>
                    {createVlanMutation.isPending || updateVlanMutation.isPending ? "Guardando..." : "Guardar"}
                  </Button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* ========== PORT MODAL ========== */}
        {showPortModal && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">
                {selectedPort ? "Editar Puerto" : "Nuevo Puerto"}
              </h2>
              <form onSubmit={(e) => {
                e.preventDefault();
                if (selectedPort) {
                  const { switch_id, ...updateData } = portForm;
                  updatePortMutation.mutate({ id: selectedPort.id, data: updateData });
                } else {
                  const { switch_id, ...createData } = portForm;
                  if (switch_id) {
                    createPortMutation.mutate({ switchId: switch_id, data: createData });
                  }
                }
              }} className="space-y-4">
                <div>
                  <label className="text-sm font-medium">Switch *</label>
                  <Combobox
                    value={portForm.switch_id?.toString() || ""}
                    onValueChange={(value) => setPortForm({ ...portForm, switch_id: parseInt(value) })}
                    disabled={!!selectedPort}
                    options={(switches || []).map((sw) => ({ value: sw.id.toString(), label: sw.name }))}
                    placeholder="Seleccionar switch"
                    searchPlaceholder="Buscar switch..."
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Puerto *</label>
                  <Input
                    value={portForm.port_number}
                    onChange={(e) => setPortForm({ ...portForm, port_number: e.target.value })}
                    placeholder="Gi0/1"
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">VLAN</label>
                  <Combobox
                    value={portForm.vlan_id?.toString() || "none"}
                    onValueChange={(value) => setPortForm({ ...portForm, vlan_id: value === "none" ? null : parseInt(value) })}
                    options={[{ value: "none", label: "Sin VLAN" }, ...(vlans || []).map((vlan) => ({ value: vlan.id.toString(), label: `VLAN ${vlan.vlan_number} - ${vlan.name}` }))]}
                    placeholder="Seleccionar VLAN"
                    searchPlaceholder="Buscar VLAN..."
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Interfaz de Red</label>
                  <Combobox
                    value={portForm.interface_id?.toString() || "none"}
                    onValueChange={(value) => setPortForm({ ...portForm, interface_id: value === "none" ? null : parseInt(value) })}
                    options={[
                      { value: "none", label: "Sin interfaz" },
                      ...(devices || []).flatMap((device) =>
                        (device.interfaces || []).map((iface) => ({
                          value: iface.id.toString(),
                          label: `${device.name} - ${iface.name} (${iface.ip_address || "Sin IP"})`,
                        }))
                      ),
                    ]}
                    placeholder="Seleccionar interfaz"
                    searchPlaceholder="Buscar interfaz..."
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Descripción</label>
                  <Input
                    value={portForm.description || ""}
                    onChange={(e) => setPortForm({ ...portForm, description: e.target.value || null })}
                  />
                </div>
                <div className="flex gap-2 justify-end">
                  <Button type="button" variant="outline" onClick={() => setShowPortModal(false)}>
                    Cancelar
                  </Button>
                  <Button
                    type="submit"
                    disabled={createPortMutation.isPending || updatePortMutation.isPending || (!selectedPort && !portForm.switch_id)}
                  >
                    {createPortMutation.isPending || updatePortMutation.isPending ? "Guardando..." : "Guardar"}
                  </Button>
                </div>
              </form>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
