"use client";

import { useQuery } from "@tanstack/react-query";
import { subnetService, locationService, networkLevelService } from "@/lib/services";
import { Subnet, Location as LocationType, NetworkLevel } from "@/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Combobox } from "@/components/ui/combobox";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { TableStyleSelector, tableStyles, useTableStyle } from "@/components/ui/table-style-selector";
import { Plus, Trash2, Edit } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "@/i18n/i18n-provider";
import { usePermissions } from "@/lib/permissions";
import { FilterButton, FilterPanel, ListPagination, NoMatches } from "@/components/list-filters";
import { useListFilters, type FilterField } from "@/lib/list-filters";

export default function SubnetsPage() {
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [showEditModal, setShowEditModal] = useState(false);
  const [selectedSubnet, setSelectedSubnet] = useState<Subnet | null>(null);
  const { tableStyle, setTableStyle } = useTableStyle();
  const { t } = useTranslation();
  const { can } = usePermissions();
  const [formData, setFormData] = useState({
    name: "",
    location_id: null as number | null,
    network_level_id: null as number | null,
    subnet: "",
    default_gateway: "",
    netmask: "",
    max_devices: 254,
  });

  const { data: subnets, isLoading, refetch } = useQuery({
    queryKey: ["subnets"],
    queryFn: () => subnetService.getSubnets(),
  });

  const { data: locations } = useQuery({
    queryKey: ["locations"],
    queryFn: () => locationService.getLocations(),
  });

  const { data: networkLevels } = useQuery({
    queryKey: ["network-levels"],
    queryFn: () => networkLevelService.getNetworkLevels(),
  });

  const filterFields = useMemo<FilterField<Subnet>[]>(() => [
    { key: "name", label: "Nombre", type: "text", value: (s) => s.name },
    {
      key: "location", label: "Ubicación", type: "select", value: (s) => s.location_id,
      options: (locations || []).map((l) => ({ value: l.id.toString(), label: l.name })),
    },
    {
      key: "level", label: "Nivel de Red", type: "select", value: (s) => s.network_level_id,
      options: (networkLevels || []).map((l) => ({ value: l.id.toString(), label: l.name })),
    },
    { key: "subnet", label: "Subnet", type: "text", value: (s) => s.subnet },
    { key: "gateway", label: "Gateway", type: "text", value: (s) => s.default_gateway },
  ], [locations, networkLevels]);
  const list = useListFilters(subnets, filterFields);

  const handleCreate = () => {
    setFormData({
      name: "",
      location_id: null,
      network_level_id: null,
      subnet: "",
      default_gateway: "",
      netmask: "",
      max_devices: 254,
    });
    setSelectedSubnet(null);
    setShowCreateModal(true);
  };

  const handleEdit = (subnet: Subnet) => {
    setFormData({
      name: subnet.name,
      location_id: subnet.location_id,
      network_level_id: subnet.network_level_id,
      subnet: subnet.subnet,
      default_gateway: subnet.default_gateway,
      netmask: subnet.netmask,
      max_devices: subnet.max_devices,
    });
    setSelectedSubnet(subnet);
    setShowEditModal(true);
  };

  const handleSubmit = async () => {
    if (!formData.name.trim()) {
      alert(t("subnets.nameRequired"));
      return;
    }
    if (!formData.subnet.trim()) {
      alert(t("subnets.subnetRequired"));
      return;
    }
    if (!/^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\/\d{1,2}$/.test(formData.subnet)) {
      alert(t("subnets.invalidFormat"));
      return;
    }
    if (!formData.default_gateway.trim()) {
      alert(t("subnets.gatewayRequired"));
      return;
    }
    if (!formData.netmask.trim()) {
      alert(t("subnets.netmaskRequired"));
      return;
    }
    if (!formData.max_devices || formData.max_devices <= 0) {
      alert(t("subnets.maxDevicesRequired"));
      return;
    }

    try {
      // Build payload, resolving location name for backward compat
      const locationName = formData.location_id
        ? locations?.find(l => l.id === formData.location_id)?.name || ""
        : "";

      const payload = {
        name: formData.name,
        location: locationName,
        location_id: formData.location_id,
        network_level_id: formData.network_level_id,
        subnet: formData.subnet,
        default_gateway: formData.default_gateway,
        netmask: formData.netmask,
        max_devices: formData.max_devices,
      };

      if (selectedSubnet) {
        await subnetService.updateSubnet(selectedSubnet.id, payload);
      } else {
        await subnetService.createSubnet(payload);
      }
      setShowCreateModal(false);
      setShowEditModal(false);
      refetch();
    } catch (error: any) {
      console.error("Error saving subnet:", error);
      if (error.response?.data?.detail) {
        if (Array.isArray(error.response.data.detail)) {
          const errorMessages = error.response.data.detail.map((d: any) => d.msg).join(", ");
          alert(`${t("common.error")}: ${errorMessages}`);
        } else {
          alert(`${t("common.error")}: ${error.response.data.detail}`);
        }
      } else {
        alert(t("common.error"));
      }
    }
  };

  const handleDelete = async (id: number) => {
    if (confirm(t("subnets.confirmDelete"))) {
      try {
        await subnetService.deleteSubnet(id);
        refetch();
      } catch (error) {
        alert("Error al eliminar la subred");
      }
    }
  };

  if (isLoading) {
    return <div className="min-h-screen flex items-center justify-center">Loading...</div>;
  }

  return (
    <div className="min-h-screen bg-background">
      <div className="container mx-auto p-6">
        <div className="flex justify-between items-center mb-6">
          <h1 className="text-3xl font-bold">Subredes</h1>
          <div className="flex gap-2">
            <TableStyleSelector value={tableStyle} onChange={setTableStyle} />
            <FilterButton count={list.activeCount} onClick={list.toggleFilters} />
            {can("subnet_create") && (
            <Button onClick={handleCreate}>
              <Plus className="mr-2 h-4 w-4" /> Agregar Subred
            </Button>
            )}
          </div>
        </div>

        <FilterPanel list={list} />

        <div className="border rounded-md overflow-hidden">
        <Table className={tableStyles[tableStyle].tableClass}>
          <TableHeader>
            <TableRow>
              <TableHead className={tableStyles[tableStyle].cellClass}>Nombre</TableHead>
              <TableHead className={tableStyles[tableStyle].cellClass}>Ubicación</TableHead>
              <TableHead className={tableStyles[tableStyle].cellClass}>Nivel de Red</TableHead>
              <TableHead className={tableStyles[tableStyle].cellClass}>Subnet</TableHead>
              <TableHead className={tableStyles[tableStyle].cellClass}>Gateway</TableHead>
              <TableHead className={tableStyles[tableStyle].cellClass}>Máscara</TableHead>
              <TableHead className={tableStyles[tableStyle].cellClass}>Dispositivos</TableHead>
              <TableHead className={`text-right ${tableStyles[tableStyle].cellClass}`}>Acciones</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {list.pagination.rows.map((subnet) => (
              <TableRow key={subnet.id} className={tableStyles[tableStyle].rowClass}>
                <TableCell className={`font-medium ${tableStyles[tableStyle].cellClass}`}>{subnet.name}</TableCell>
                <TableCell className={tableStyles[tableStyle].cellClass}>{subnet.location_name || "-"}</TableCell>
                <TableCell className={tableStyles[tableStyle].cellClass}>{subnet.network_level_name || "-"}</TableCell>
                <TableCell className={`font-mono ${tableStyles[tableStyle].cellClass}`}>{subnet.subnet}</TableCell>
                <TableCell className={tableStyles[tableStyle].cellClass}>{subnet.default_gateway}</TableCell>
                <TableCell className={tableStyles[tableStyle].cellClass}>{subnet.netmask}</TableCell>
                <TableCell className={tableStyles[tableStyle].cellClass}>
                  <div>{subnet.current_devices} / {subnet.max_devices}</div>
                  <div
                    className="text-xs text-muted-foreground"
                    title="Red, broadcast y gateway reservados"
                  >
                    {subnet.free_ips} de {subnet.usable_ips} IPs libres
                  </div>
                </TableCell>
                <TableCell className={`text-right ${tableStyles[tableStyle].cellClass}`}>
                  <div className="flex gap-2 justify-end">
                    {can("subnet_update") && (
                    <Button size="sm" variant="outline" onClick={() => handleEdit(subnet)}>
                      <Edit className="h-3 w-3" />
                    </Button>
                    )}
                    {can("subnet_delete") && (
                    <Button size="sm" variant="destructive" onClick={() => handleDelete(subnet.id)}>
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

        <NoMatches list={list} />
        <ListPagination pagination={list.pagination} />

        {subnets?.length === 0 && (
          <div className="text-center py-12">
            <p className="text-muted-foreground">No hay subredes registradas.</p>
          </div>
        )}

        {(showCreateModal || showEditModal) && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">
                {selectedSubnet ? "Editar Subred" : "Nueva Subred"}
              </h2>
              <div className="space-y-4">
                <div>
                  <label className="text-sm font-medium">Nombre *</label>
                  <Input
                    value={formData.name}
                    onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Ubicación</label>
                  <Combobox
                    value={formData.location_id?.toString() || ""}
                    onValueChange={(value) => setFormData({ ...formData, location_id: value ? parseInt(value) : null })}
                    options={(locations || []).map((location) => ({ value: location.id.toString(), label: location.name }))}
                    placeholder="Seleccionar ubicación"
                    searchPlaceholder="Buscar ubicación..."
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Nivel de Red</label>
                  <Combobox
                    value={formData.network_level_id?.toString() || ""}
                    onValueChange={(value) => setFormData({ ...formData, network_level_id: value ? parseInt(value) : null })}
                    options={(networkLevels || []).map((level) => ({ value: level.id.toString(), label: level.name }))}
                    placeholder="Seleccionar nivel de red"
                    searchPlaceholder="Buscar nivel..."
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Subnet (CIDR) *</label>
                  <Input
                    placeholder="192.168.1.0/24"
                    value={formData.subnet}
                    onChange={(e) => setFormData({ ...formData, subnet: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Gateway</label>
                  <Input
                    placeholder="192.168.1.1"
                    value={formData.default_gateway}
                    onChange={(e) => setFormData({ ...formData, default_gateway: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Máscara</label>
                  <Input
                    placeholder="255.255.255.0"
                    value={formData.netmask}
                    onChange={(e) => setFormData({ ...formData, netmask: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Máximo de Dispositivos *</label>
                  <Input
                    type="number"
                    value={formData.max_devices}
                    onChange={(e) => {
                      const value = parseInt(e.target.value);
                      if (!isNaN(value) && value > 0 && value <= 254) {
                        setFormData({ ...formData, max_devices: value });
                      }
                    }}
                    required
                    min={1}
                    max={254}
                  />
                </div>
                <div className="flex gap-2 justify-end">
                  <Button variant="outline" onClick={() => { setShowCreateModal(false); setShowEditModal(false); }}>
                    Cancelar
                  </Button>
                  <Button onClick={handleSubmit}>
                    {selectedSubnet ? "Actualizar" : "Crear"}
                  </Button>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
