import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  applyFilters,
  DEFAULT_PAGE_SIZE,
  normalizeText,
  paginate,
  useListFilters,
  usePagination,
  type FilterField,
} from "@/lib/list-filters";

interface Row {
  id: number;
  name: string;
  location_id: number | null;
}

const FIELDS: FilterField<Row>[] = [
  { key: "name", label: "Nombre", type: "text", value: (r) => r.name },
  { key: "location", label: "Ubicación", type: "select", value: (r) => r.location_id, options: [] },
];

const rows = (n: number): Row[] =>
  Array.from({ length: n }, (_, i) => ({ id: i + 1, name: `Equipo ${i + 1}`, location_id: (i % 3) + 1 }));

describe("normalizeText", () => {
  it("ignora mayusculas y acentos", () => {
    expect(normalizeText("Ubicación NORTE")).toBe("ubicacion norte");
    expect(normalizeText(null)).toBe("");
  });
});

describe("applyFilters", () => {
  const data: Row[] = [
    { id: 1, name: "Tablero Compresión", location_id: 1 },
    { id: 2, name: "Tablero Bombas", location_id: 2 },
    { id: 3, name: "PLC Compresion", location_id: 2 },
  ];

  it("sin filtros devuelve todo", () => {
    expect(applyFilters(data, FIELDS, {})).toEqual(data);
    expect(applyFilters(data, FIELDS, { name: "" })).toEqual(data);
  });

  it("texto: contiene, sin distinguir mayusculas ni acentos", () => {
    expect(applyFilters(data, FIELDS, { name: "compresion" }).map((r) => r.id)).toEqual([1, 3]);
  });

  it("desplegable: igualdad por id", () => {
    expect(applyFilters(data, FIELDS, { location: "2" }).map((r) => r.id)).toEqual([2, 3]);
  });

  it("combina los filtros (todos deben cumplirse)", () => {
    expect(applyFilters(data, FIELDS, { name: "tablero", location: "2" }).map((r) => r.id)).toEqual([2]);
  });

  it("un valor vacio no coincide con un desplegable elegido", () => {
    const withNull = [...data, { id: 4, name: "Sin ubicación", location_id: null }];
    expect(applyFilters(withNull, FIELDS, { location: "1" }).map((r) => r.id)).toEqual([1]);
  });
});

describe("paginate", () => {
  it("corta la pagina e informa el rango", () => {
    const slice = paginate(rows(45), 1, 20);
    expect(slice.rows.map((r) => r.id)).toEqual(Array.from({ length: 20 }, (_, i) => i + 21));
    expect(slice).toMatchObject({ page: 1, totalPages: 3, start: 21, end: 40, total: 45 });
  });

  it("la ultima pagina puede venir incompleta", () => {
    expect(paginate(rows(45), 2, 20)).toMatchObject({ start: 41, end: 45 });
  });

  it("si la lista se achico, muestra la ultima pagina que existe", () => {
    expect(paginate(rows(15), 4, 10)).toMatchObject({ page: 1, start: 11, end: 15 });
  });

  it("lista vacia", () => {
    expect(paginate([], 0, 10)).toMatchObject({ rows: [], page: 0, totalPages: 1, start: 0, end: 0, total: 0 });
  });
});

describe("usePagination", () => {
  it("vuelve a la primera pagina al cambiar el tamano o la clave", () => {
    const data = rows(250);
    const { result, rerender } = renderHook(({ key }) => usePagination(data, key), {
      initialProps: { key: "a" },
    });
    expect(result.current.pageSize).toBe(DEFAULT_PAGE_SIZE);

    act(() => result.current.setPage(3));
    expect(result.current.page).toBe(3);

    act(() => result.current.setPageSize(50));
    expect(result.current).toMatchObject({ page: 0, pageSize: 50, totalPages: 5 });

    act(() => result.current.setPage(2));
    rerender({ key: "b" });
    expect(result.current.page).toBe(0);
  });
});

describe("useListFilters", () => {
  it("filtra, cuenta filtros activos y vuelve a la pagina 1 al filtrar", () => {
    const data = rows(60);
    const { result } = renderHook(() => useListFilters(data, FIELDS));

    act(() => result.current.pagination.setPage(2));
    expect(result.current.pagination.page).toBe(2);

    act(() => result.current.setValue("location", "1"));
    expect(result.current.activeCount).toBe(1);
    expect(result.current.filtered).toHaveLength(20);
    expect(result.current.pagination.page).toBe(0);

    act(() => result.current.setValue("name", "no existe"));
    expect(result.current.noMatches).toBe(true);

    act(() => result.current.clear());
    expect(result.current.activeCount).toBe(0);
    expect(result.current.filtered).toHaveLength(60);
  });
});
