"use client";

import { useState } from "react";
import { createPortal } from "react-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { locationService, sectorService, instalacionService } from "@/lib/services";
import { Location as LocationType, Sector, Instalacion, LocationCreate, SectorCreate, InstalacionCreate } from "@/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Plus } from "lucide-react";

export interface LocationHierarchyValue {
  location_id: number | null;
  sector_id: number | null;
  instalacion_id: number | null;
}

interface LocationHierarchyFieldsProps {
  value: LocationHierarchyValue;
  onChange: (value: LocationHierarchyValue) => void;
  locations: LocationType[];
  sectors: Sector[];
  instalaciones: Instalacion[];
}

/**
 * Selects en cascada de Ubicacion -> Locacion (Sector) -> Instalacion, con un
 * boton "+" junto a cada uno para crear la entidad sin salir del formulario
 * de dispositivo. Reutilizado por CreateDeviceForm y EditDeviceForm.
 */
export function LocationHierarchyFields({ value, onChange, locations, sectors, instalaciones }: LocationHierarchyFieldsProps) {
  const queryClient = useQueryClient();

  const [showLocationModal, setShowLocationModal] = useState(false);
  const [showSectorModal, setShowSectorModal] = useState(false);
  const [showInstalacionModal, setShowInstalacionModal] = useState(false);

  const [locationForm, setLocationForm] = useState<LocationCreate>({ name: "", description: "" });
  const [sectorForm, setSectorForm] = useState<SectorCreate>({ name: "", location_id: value.location_id, description: "" });
  const [instalacionForm, setInstalacionForm] = useState<InstalacionCreate>({ name: "", locacion_id: value.sector_id, description: "" });

  const createLocationMutation = useMutation({
    mutationFn: (location: LocationCreate) => locationService.createLocation(location),
    onSuccess: (created: LocationType) => {
      queryClient.invalidateQueries({ queryKey: ["locations"] });
      setShowLocationModal(false);
      setLocationForm({ name: "", description: "" });
      onChange({ location_id: created.id, sector_id: null, instalacion_id: null });
    },
  });

  const createSectorMutation = useMutation({
    mutationFn: (sector: SectorCreate) => sectorService.createSector(sector),
    onSuccess: (created: Sector) => {
      queryClient.invalidateQueries({ queryKey: ["sectors"] });
      setShowSectorModal(false);
      setSectorForm({ name: "", location_id: value.location_id, description: "" });
      onChange({ location_id: created.location_id, sector_id: created.id, instalacion_id: null });
    },
  });

  const createInstalacionMutation = useMutation({
    mutationFn: (instalacion: InstalacionCreate) => instalacionService.createInstalacion(instalacion),
    onSuccess: (created: Instalacion) => {
      queryClient.invalidateQueries({ queryKey: ["instalaciones"] });
      setShowInstalacionModal(false);
      setInstalacionForm({ name: "", locacion_id: value.sector_id, description: "" });
      const parentSector = sectors.find((s) => s.id === created.locacion_id);
      onChange({
        location_id: parentSector?.location_id ?? value.location_id,
        sector_id: created.locacion_id,
        instalacion_id: created.id,
      });
    },
  });

  return (
    <>
      <div>
        <div className="flex items-center justify-between">
          <label className="text-sm font-medium">Ubicación</label>
          <button
            type="button"
            onClick={() => {
              setLocationForm({ name: "", description: "" });
              setShowLocationModal(true);
            }}
            className="text-muted-foreground hover:text-foreground"
            title="Nueva ubicación"
          >
            <Plus className="h-4 w-4" />
          </button>
        </div>
        <Select
          value={value.location_id?.toString() || ""}
          onValueChange={(v) => {
            const locationId = v ? parseInt(v) : null;
            onChange({ location_id: locationId, sector_id: null, instalacion_id: null });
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
        <div className="flex items-center justify-between">
          <label className="text-sm font-medium">Locación</label>
          <button
            type="button"
            onClick={() => {
              setSectorForm({ name: "", location_id: value.location_id, description: "" });
              setShowSectorModal(true);
            }}
            className="text-muted-foreground hover:text-foreground"
            title="Nueva locación"
          >
            <Plus className="h-4 w-4" />
          </button>
        </div>
        <Select
          value={value.sector_id?.toString() || ""}
          onValueChange={(v) => {
            const sectorId = v ? parseInt(v) : null;
            onChange({ ...value, sector_id: sectorId, instalacion_id: null });
          }}
          disabled={!value.location_id}
        >
          <SelectTrigger>
            <SelectValue placeholder={value.location_id ? "Seleccionar locación" : "Seleccione primero una ubicación"} />
          </SelectTrigger>
          <SelectContent>
            {sectors
              .filter((sector) => sector.location_id === value.location_id)
              .map((sector) => (
                <SelectItem key={sector.id} value={sector.id.toString()}>
                  {sector.name}
                </SelectItem>
              ))}
          </SelectContent>
        </Select>
      </div>

      <div>
        <div className="flex items-center justify-between">
          <label className="text-sm font-medium">Instalación</label>
          <button
            type="button"
            onClick={() => {
              setInstalacionForm({ name: "", locacion_id: value.sector_id, description: "" });
              setShowInstalacionModal(true);
            }}
            className="text-muted-foreground hover:text-foreground"
            title="Nueva instalación"
          >
            <Plus className="h-4 w-4" />
          </button>
        </div>
        <Select
          value={value.instalacion_id?.toString() || ""}
          onValueChange={(v) => {
            onChange({ ...value, instalacion_id: v ? parseInt(v) : null });
          }}
          disabled={!value.sector_id}
        >
          <SelectTrigger>
            <SelectValue placeholder={value.sector_id ? "Seleccionar instalación" : "Seleccione primero una locación"} />
          </SelectTrigger>
          <SelectContent>
            {instalaciones
              .filter((inst) => inst.locacion_id === value.sector_id)
              .map((inst) => (
                <SelectItem key={inst.id} value={inst.id.toString()}>
                  {inst.name}
                </SelectItem>
              ))}
          </SelectContent>
        </Select>
      </div>

      {showLocationModal && createPortal(
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-[60]">
          <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
            <h2 className="text-xl font-bold mb-4">Nueva Ubicación</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                createLocationMutation.mutate(locationForm);
              }}
              className="space-y-4"
            >
              <div>
                <label className="text-sm font-medium">Nombre *</label>
                <Input
                  value={locationForm.name}
                  onChange={(e) => setLocationForm({ ...locationForm, name: e.target.value })}
                  required
                  autoFocus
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
                <Button type="submit" disabled={createLocationMutation.isPending}>
                  {createLocationMutation.isPending ? "Creando..." : "Crear"}
                </Button>
              </div>
            </form>
          </div>
        </div>,
        document.body
      )}

      {showSectorModal && createPortal(
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-[60]">
          <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
            <h2 className="text-xl font-bold mb-4">Nueva Locación</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                createSectorMutation.mutate(sectorForm);
              }}
              className="space-y-4"
            >
              <div>
                <label className="text-sm font-medium">Nombre *</label>
                <Input
                  value={sectorForm.name}
                  onChange={(e) => setSectorForm({ ...sectorForm, name: e.target.value })}
                  required
                  autoFocus
                />
              </div>
              <div>
                <label className="text-sm font-medium">Ubicación *</label>
                <Select
                  value={sectorForm.location_id?.toString() || ""}
                  onValueChange={(v) => setSectorForm({ ...sectorForm, location_id: v ? parseInt(v) : null })}
                  required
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
                <Button type="submit" disabled={createSectorMutation.isPending}>
                  {createSectorMutation.isPending ? "Creando..." : "Crear"}
                </Button>
              </div>
            </form>
          </div>
        </div>,
        document.body
      )}

      {showInstalacionModal && createPortal(
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-[60]">
          <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
            <h2 className="text-xl font-bold mb-4">Nueva Instalación</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                createInstalacionMutation.mutate(instalacionForm);
              }}
              className="space-y-4"
            >
              <div>
                <label className="text-sm font-medium">Nombre *</label>
                <Input
                  value={instalacionForm.name}
                  onChange={(e) => setInstalacionForm({ ...instalacionForm, name: e.target.value })}
                  required
                  autoFocus
                />
              </div>
              <div>
                <label className="text-sm font-medium">Locación *</label>
                <Select
                  value={instalacionForm.locacion_id?.toString() || ""}
                  onValueChange={(v) => setInstalacionForm({ ...instalacionForm, locacion_id: v ? parseInt(v) : null })}
                  required
                >
                  <SelectTrigger>
                    <SelectValue placeholder="Seleccionar locación" />
                  </SelectTrigger>
                  <SelectContent>
                    {sectors.map((sector) => (
                      <SelectItem key={sector.id} value={sector.id.toString()}>
                        {sector.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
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
                <Button type="submit" disabled={createInstalacionMutation.isPending}>
                  {createInstalacionMutation.isPending ? "Creando..." : "Crear"}
                </Button>
              </div>
            </form>
          </div>
        </div>,
        document.body
      )}
    </>
  );
}
