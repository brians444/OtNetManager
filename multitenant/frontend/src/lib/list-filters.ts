"use client";

import { useMemo, useState } from "react";

/** Tamanos de pagina que ofrecen las listas. */
export const PAGE_SIZES = [10, 20, 50, 100] as const;
export const DEFAULT_PAGE_SIZE = 20;

export interface FilterOption {
  value: string;
  label: string;
}

/**
 * Un campo del panel de filtros. `text` busca el texto escrito dentro del valor
 * (sin distinguir mayusculas ni acentos); `select` compara por igualdad con la
 * opcion elegida (por ejemplo, el id de una ubicacion).
 */
export type FilterField<T> =
  | {
      key: string;
      label: string;
      type: "text";
      value: (row: T) => string | number | null | undefined;
    }
  | {
      key: string;
      label: string;
      type: "select";
      value: (row: T) => string | number | null | undefined;
      options: FilterOption[];
    };

export type FilterValues = Record<string, string>;

/** Minusculas y sin acentos, para comparar "Ubicación" con "ubicacion". */
export function normalizeText(value: unknown): string {
  return String(value ?? "")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .trim();
}

export function applyFilters<T>(rows: T[], fields: FilterField<T>[], values: FilterValues): T[] {
  const active = fields.filter((field) => (values[field.key] ?? "") !== "");
  if (active.length === 0) return rows;
  return rows.filter((row) =>
    active.every((field) => {
      const wanted = values[field.key];
      const actual = field.value(row);
      if (field.type === "select") return String(actual ?? "") === wanted;
      return normalizeText(actual).includes(normalizeText(wanted));
    })
  );
}

export interface PageSlice<T> {
  rows: T[];
  /** Pagina mostrada (base 0), ya ajustada si la lista se achico. */
  page: number;
  totalPages: number;
  /** Posiciones 1-based del primer y ultimo registro mostrado (0 si no hay). */
  start: number;
  end: number;
  total: number;
}

export function paginate<T>(rows: T[], page: number, pageSize: number): PageSlice<T> {
  const total = rows.length;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const current = Math.min(Math.max(0, page), totalPages - 1);
  const from = current * pageSize;
  const pageRows = rows.slice(from, from + pageSize);
  return {
    rows: pageRows,
    page: current,
    totalPages,
    start: total === 0 ? 0 : from + 1,
    end: from + pageRows.length,
    total,
  };
}

/**
 * Paginacion de una lista ya filtrada. Vuelve a la primera pagina cuando
 * cambia `resetKey` (por ejemplo, los filtros) o el tamano de pagina.
 */
export function usePagination<T>(rows: T[] | undefined, resetKey = "") {
  const [pageSize, setPageSizeState] = useState<number>(DEFAULT_PAGE_SIZE);
  const [state, setState] = useState({ page: 0, resetKey });

  // Ajuste durante el render (patron recomendado por React) en lugar de un efecto.
  let page = state.page;
  if (state.resetKey !== resetKey) {
    page = 0;
    setState({ page: 0, resetKey });
  }

  const slice = useMemo(() => paginate(rows ?? [], page, pageSize), [rows, page, pageSize]);

  return {
    ...slice,
    pageSize,
    setPage: (next: number) => setState({ page: next, resetKey }),
    setPageSize: (size: number) => {
      setPageSizeState(size);
      setState({ page: 0, resetKey });
    },
  };
}

export type Pagination<T> = ReturnType<typeof usePagination<T>>;

/** Panel de filtros (abierto o cerrado), valores, filas filtradas y paginacion. */
export function useListFilters<T>(rows: T[] | undefined, fields: FilterField<T>[]) {
  const [values, setValues] = useState<FilterValues>({});
  const [showFilters, setShowFilters] = useState(false);

  const filtered = useMemo(() => applyFilters(rows ?? [], fields, values), [rows, fields, values]);
  const pagination = usePagination(filtered, JSON.stringify(values));

  return {
    fields,
    values,
    setValue: (key: string, value: string) => setValues((prev) => ({ ...prev, [key]: value })),
    clear: () => setValues({}),
    activeCount: Object.values(values).filter((v) => v !== "").length,
    showFilters,
    toggleFilters: () => setShowFilters((prev) => !prev),
    filtered,
    pagination,
    /** Hay registros, pero ninguno pasa los filtros. */
    noMatches: (rows?.length ?? 0) > 0 && filtered.length === 0,
  };
}

export type ListFilters<T> = ReturnType<typeof useListFilters<T>>;
