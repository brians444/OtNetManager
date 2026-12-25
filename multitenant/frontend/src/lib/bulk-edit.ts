"use client";

import { useState } from "react";

/** Regla de renombrado en lote, igual que en la edicion en lote de dispositivos. */
export interface RenameRule {
  mode: "replace" | "prefix" | "suffix";
  find: string;
  replace: string;
  prefix: string;
  suffix: string;
}

export const EMPTY_RENAME_RULE: RenameRule = { mode: "replace", find: "", replace: "", prefix: "", suffix: "" };

export function applyRenameRule(name: string, rule: RenameRule): string {
  if (rule.mode === "replace") return rule.find ? name.split(rule.find).join(rule.replace) : name;
  if (rule.mode === "prefix") return `${rule.prefix}${name}`;
  return `${name}${rule.suffix}`;
}

export interface RenamePreviewRow {
  id: number;
  oldName: string;
  newName: string;
}

/** Nombres que cambian con la regla (los que quedan iguales no se envian). */
export function renamePreview(rows: { id: number; name: string }[], rule: RenameRule): RenamePreviewRow[] {
  return rows
    .map((row) => ({ id: row.id, oldName: row.name, newName: applyRenameRule(row.name, rule) }))
    .filter((row) => row.newName !== row.oldName);
}

/** Modo seleccion con casillas: activar/desactivar, marcar filas y "todas". */
export function useBulkSelection() {
  const [selectionMode, setSelectionMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());

  const allSelected = (ids: number[]) => ids.length > 0 && ids.every((id) => selectedIds.has(id));

  return {
    selectionMode,
    selectedIds,
    toggleSelectionMode: () => {
      setSelectionMode((prev) => !prev);
      setSelectedIds(new Set());
    },
    toggle: (id: number) =>
      setSelectedIds((prev) => {
        const next = new Set(prev);
        if (next.has(id)) next.delete(id);
        else next.add(id);
        return next;
      }),
    /** Marca todas las filas filtradas (no solo la pagina visible), o las desmarca. */
    toggleAll: (ids: number[]) => setSelectedIds(allSelected(ids) ? new Set() : new Set(ids)),
    allSelected,
    clear: () => setSelectedIds(new Set()),
  };
}

export type BulkSelection = ReturnType<typeof useBulkSelection>;
