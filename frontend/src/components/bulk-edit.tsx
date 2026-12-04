"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ListChecks, PencilLine } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Combobox } from "@/components/ui/combobox";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { EMPTY_RENAME_RULE, renamePreview, type BulkSelection, type RenameRule } from "@/lib/bulk-edit";
import type { FilterOption } from "@/lib/list-filters";
import type { DeviceBulkRenameItem, DeviceBulkUpdateResponse } from "@/types";

/** Boton "Edicion en lote" que activa las casillas, igual que en Dispositivos. */
export function BulkEditButton({ selection }: { selection: BulkSelection }) {
  return (
    <Button
      variant={selection.selectionMode ? "secondary" : "outline"}
      onClick={selection.toggleSelectionMode}
      title="Edición en lote"
    >
      <ListChecks className="h-4 w-4 mr-2" /> Edición en lote
    </Button>
  );
}

/** Barra "N seleccionadas" con Editar en lote y Cancelar selección. */
export function BulkSelectionBar({ selection, onEdit }: { selection: BulkSelection; onEdit: () => void }) {
  const count = selection.selectedIds.size;
  if (count === 0) return null;
  return (
    <div className="flex items-center justify-between mb-3 px-3 py-2 rounded-md border bg-muted/50">
      <span className="text-sm font-medium">
        {count} seleccionada{count > 1 ? "s" : ""}
      </span>
      <div className="flex gap-2">
        <Button size="sm" onClick={onEdit}>
          <PencilLine className="mr-2 h-4 w-4" /> Editar en lote
        </Button>
        <Button size="sm" variant="outline" onClick={selection.clear}>
          Cancelar selección
        </Button>
      </div>
    </div>
  );
}

export interface BulkChanges {
  parentId?: number;
  description?: string;
  names?: DeviceBulkRenameItem[];
}

interface BulkEditDialogProps {
  /** "locación" / "locaciones", para los textos. */
  singular: string;
  plural: string;
  rows: { id: number; name: string }[];
  /** Campo "padre" que se puede cambiar: la ubicacion de una locacion, o la locacion de una instalacion. */
  parent: { label: string; options: FilterOption[]; hint?: string };
  onApply: (changes: BulkChanges) => Promise<DeviceBulkUpdateResponse>;
  /** `changed` indica si se aplico algo (para limpiar la seleccion). */
  onClose: (changed: boolean) => void;
}

function errorDetail(error: unknown): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof detail === "string" ? detail : "No se pudo aplicar la edición en lote.";
}

export function BulkEditDialog({ singular, plural, rows, parent, onApply, onClose }: BulkEditDialogProps) {
  const [parentField, setParentField] = useState({ enabled: false, value: "" });
  const [description, setDescription] = useState({ enabled: false, value: "" });
  const [rename, setRename] = useState<{ enabled: boolean; rule: RenameRule }>({ enabled: false, rule: EMPTY_RENAME_RULE });
  const [result, setResult] = useState<{ response: DeviceBulkUpdateResponse; attempted: number } | null>(null);

  const preview = rename.enabled ? renamePreview(rows, rename.rule) : [];
  const setRule = (patch: Partial<RenameRule>) => setRename({ ...rename, rule: { ...rename.rule, ...patch } });

  const mutation = useMutation({
    mutationFn: () =>
      onApply({
        parentId: parentField.enabled ? Number(parentField.value) : undefined,
        description: description.enabled ? description.value : undefined,
        names: preview.length > 0 ? preview.map((p) => ({ id: p.id, name: p.newName })) : undefined,
      }),
    // Si solo se renombra, se intentan solo los registros cuyo nombre cambia.
    onSuccess: (response) =>
      setResult({ response, attempted: parentField.enabled || description.enabled ? rows.length : preview.length }),
  });

  const canApply =
    (parentField.enabled && parentField.value !== "") || description.enabled || preview.length > 0;
  const nameById = new Map(rows.map((r) => [r.id, r.name]));
  const count = rows.length;

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
      <div className="bg-background p-6 rounded-lg shadow-lg max-w-lg w-full max-h-[90vh] overflow-y-auto">
        <h2 className="text-xl font-bold mb-1">Editar en lote</h2>
        <p className="text-sm text-muted-foreground mb-4">
          {count} {count > 1 ? plural : singular} seleccionada{count > 1 ? "s" : ""}. Solo se aplican los campos marcados.
        </p>

        {result ? (
          <div className="space-y-4">
            <p className="text-sm">
              Se actualizaron {result.response.updated_count} de {result.attempted} {result.attempted === 1 ? singular : plural}.
            </p>
            {result.response.skipped.length > 0 && (
              <div className="border rounded-md divide-y">
                {result.response.skipped.map((s) => (
                  <div key={s.id} className="flex justify-between gap-4 px-3 py-2 text-sm">
                    <span>{nameById.get(s.id) ?? `ID ${s.id}`}</span>
                    <span className="text-muted-foreground text-right">{s.reason}</span>
                  </div>
                ))}
              </div>
            )}
            <div className="flex justify-end">
              <Button onClick={() => onClose(true)}>Cerrar</Button>
            </div>
          </div>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (canApply) mutation.mutate();
            }}
            className="space-y-4"
          >
            <div className="border rounded-md p-3 space-y-3">
              <label className="flex items-center gap-2 text-sm font-medium">
                <Checkbox
                  checked={parentField.enabled}
                  onCheckedChange={(checked) => setParentField({ ...parentField, enabled: !!checked })}
                />
                {parent.label}
              </label>
              {parentField.enabled && (
                <div className="pl-6 space-y-1">
                  <Combobox
                    value={parentField.value}
                    onValueChange={(value) => setParentField({ enabled: true, value })}
                    options={parent.options}
                    placeholder={parent.label}
                    searchPlaceholder="Buscar..."
                  />
                  {parent.hint && <p className="text-xs text-muted-foreground">{parent.hint}</p>}
                </div>
              )}
            </div>

            <div className="border rounded-md p-3 space-y-3">
              <label className="flex items-center gap-2 text-sm font-medium">
                <Checkbox
                  checked={description.enabled}
                  onCheckedChange={(checked) => setDescription({ ...description, enabled: !!checked })}
                />
                Descripción
              </label>
              {description.enabled && (
                <div className="pl-6 space-y-1">
                  <Input
                    value={description.value}
                    onChange={(e) => setDescription({ enabled: true, value: e.target.value })}
                    placeholder="Descripción"
                  />
                  <p className="text-xs text-muted-foreground">Vacía borra la descripción actual.</p>
                </div>
              )}
            </div>

            <div className="border rounded-md p-3 space-y-3">
              <label className="flex items-center gap-2 text-sm font-medium">
                <Checkbox
                  checked={rename.enabled}
                  onCheckedChange={(checked) => setRename({ ...rename, enabled: !!checked })}
                />
                Nombre (buscar/reemplazar, prefijo o sufijo)
              </label>
              {rename.enabled && (
                <div className="pl-6 space-y-3">
                  <Select value={rename.rule.mode} onValueChange={(v) => setRule({ mode: v as RenameRule["mode"] })}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="replace">Reemplazar texto</SelectItem>
                      <SelectItem value="prefix">Agregar prefijo</SelectItem>
                      <SelectItem value="suffix">Agregar sufijo</SelectItem>
                    </SelectContent>
                  </Select>
                  {rename.rule.mode === "replace" && (
                    <div className="grid grid-cols-2 gap-2">
                      <Input placeholder="Buscar" value={rename.rule.find} onChange={(e) => setRule({ find: e.target.value })} />
                      <Input
                        placeholder="Reemplazar por"
                        value={rename.rule.replace}
                        onChange={(e) => setRule({ replace: e.target.value })}
                      />
                    </div>
                  )}
                  {rename.rule.mode === "prefix" && (
                    <Input placeholder="Prefijo" value={rename.rule.prefix} onChange={(e) => setRule({ prefix: e.target.value })} />
                  )}
                  {rename.rule.mode === "suffix" && (
                    <Input placeholder="Sufijo" value={rename.rule.suffix} onChange={(e) => setRule({ suffix: e.target.value })} />
                  )}
                  <div>
                    <p className="text-xs text-muted-foreground mb-1">
                      Vista previa ({preview.length} {preview.length === 1 ? "cambio" : "cambios"}):
                    </p>
                    <div className="border rounded-md divide-y max-h-40 overflow-y-auto">
                      {preview.map((r) => (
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

            {mutation.isError && <p className="text-sm text-destructive">{errorDetail(mutation.error)}</p>}

            <div className="flex gap-2 justify-end">
              <Button type="button" variant="outline" onClick={() => onClose(false)}>
                Cancelar
              </Button>
              <Button type="submit" disabled={!canApply || mutation.isPending}>
                {mutation.isPending ? "Aplicando..." : "Aplicar"}
              </Button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
