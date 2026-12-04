import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { applyRenameRule, EMPTY_RENAME_RULE, renamePreview, useBulkSelection } from "@/lib/bulk-edit";

describe("applyRenameRule", () => {
  it("reemplaza todas las apariciones", () => {
    expect(applyRenameRule("PN-PAD-PN", { ...EMPTY_RENAME_RULE, find: "PN", replace: "PS" })).toBe("PS-PAD-PS");
  });

  it("sin texto a buscar no cambia nada", () => {
    expect(applyRenameRule("PAD1", { ...EMPTY_RENAME_RULE, replace: "X" })).toBe("PAD1");
  });

  it("prefijo y sufijo", () => {
    expect(applyRenameRule("PAD1", { ...EMPTY_RENAME_RULE, mode: "prefix", prefix: "Norte:" })).toBe("Norte:PAD1");
    expect(applyRenameRule("PAD1", { ...EMPTY_RENAME_RULE, mode: "suffix", suffix: "-B" })).toBe("PAD1-B");
  });
});

describe("renamePreview", () => {
  it("solo incluye los nombres que cambian", () => {
    const rows = [
      { id: 1, name: "PN-PAD1" },
      { id: 2, name: "PS-PAD2" },
    ];
    expect(renamePreview(rows, { ...EMPTY_RENAME_RULE, find: "PN", replace: "Norte" })).toEqual([
      { id: 1, oldName: "PN-PAD1", newName: "Norte-PAD1" },
    ]);
  });
});

describe("useBulkSelection", () => {
  it("marca, marca todas y limpia al salir del modo seleccion", () => {
    const { result } = renderHook(() => useBulkSelection());
    act(() => result.current.toggleSelectionMode());
    expect(result.current.selectionMode).toBe(true);

    act(() => result.current.toggle(2));
    expect(Array.from(result.current.selectedIds)).toEqual([2]);
    expect(result.current.allSelected([1, 2, 3])).toBe(false);

    act(() => result.current.toggleAll([1, 2, 3]));
    expect(result.current.allSelected([1, 2, 3])).toBe(true);
    act(() => result.current.toggleAll([1, 2, 3]));
    expect(result.current.selectedIds.size).toBe(0);

    act(() => result.current.toggle(1));
    act(() => result.current.toggleSelectionMode());
    expect(result.current.selectionMode).toBe(false);
    expect(result.current.selectedIds.size).toBe(0);
  });
});
