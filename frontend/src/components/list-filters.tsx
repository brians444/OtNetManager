"use client";

import { ChevronLeft, ChevronRight, Filter } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Combobox } from "@/components/ui/combobox";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useTranslation } from "@/i18n/i18n-provider";
import { PAGE_SIZES, type ListFilters, type Pagination } from "@/lib/list-filters";

/** Boton "Filtros" con la cantidad de filtros activos, igual que en Dispositivos. */
export function FilterButton({ count, onClick }: { count: number; onClick: () => void }) {
  const { t } = useTranslation();
  return (
    <Button variant="outline" onClick={onClick}>
      <Filter className="h-4 w-4 mr-2" />
      {t("common.filter")}
      {count > 0 && (
        <span className="ml-1 bg-primary text-primary-foreground rounded-full px-2 py-0.5 text-xs">{count}</span>
      )}
    </Button>
  );
}

/** Panel con un campo por columna: texto libre o lista desplegable. */
export function FilterPanel<T>({ list }: { list: ListFilters<T> }) {
  const { t } = useTranslation();
  if (!list.showFilters) return null;
  return (
    <Card className="mb-6">
      <CardContent className="pt-6">
        <div className="flex justify-between items-center mb-4">
          <h3 className="text-lg font-semibold">{t("common.filter")}</h3>
          <Button variant="outline" size="sm" onClick={list.clear}>
            {t("common.clearFilters")}
          </Button>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
          {list.fields.map((field) => (
            <div key={field.key}>
              <label className="text-sm font-medium mb-1 block">{field.label}</label>
              {field.type === "select" ? (
                <Combobox
                  value={list.values[field.key] ?? ""}
                  onValueChange={(value) => list.setValue(field.key, value)}
                  options={field.options}
                  placeholder={t("common.selectField", { field: field.label.toLowerCase() })}
                  searchPlaceholder={`${t("common.search")}...`}
                />
              ) : (
                <Input
                  placeholder={t("common.searchBy", { field: field.label.toLowerCase() })}
                  value={list.values[field.key] ?? ""}
                  onChange={(e) => list.setValue(field.key, e.target.value)}
                />
              )}
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

/** Mensaje cuando hay registros pero ninguno coincide con los filtros. */
export function NoMatches<T>({ list }: { list: ListFilters<T> }) {
  const { t } = useTranslation();
  if (!list.noMatches) return null;
  return (
    <div className="text-center py-12">
      <p className="text-muted-foreground">{t("common.noMatches")}</p>
      <Button variant="outline" size="sm" className="mt-4" onClick={list.clear}>
        {t("common.clearFilters")}
      </Button>
    </div>
  );
}

/**
 * Pie de la tabla: "1–20 de 137", filas por pagina (10/20/50/100) y paginas.
 * No se muestra si todo entra en la pagina mas chica.
 */
export function ListPagination<T>({ pagination }: { pagination: Pagination<T> }) {
  const { t } = useTranslation();
  if (pagination.total <= PAGE_SIZES[0]) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 mt-4">
      <p className="text-sm text-muted-foreground">
        {t("common.showingRange", {
          start: String(pagination.start),
          end: String(pagination.end),
          total: String(pagination.total),
        })}
      </p>
      <div className="flex flex-wrap items-center gap-4">
        <div className="flex items-center gap-2">
          <span className="text-sm text-muted-foreground">{t("common.rowsPerPage")}</span>
          <Select value={String(pagination.pageSize)} onValueChange={(v) => pagination.setPageSize(Number(v))}>
            <SelectTrigger className="w-[80px] h-8" aria-label={t("common.rowsPerPage")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {PAGE_SIZES.map((size) => (
                <SelectItem key={size} value={String(size)}>
                  {size}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <span className="text-sm text-muted-foreground">
          {t("common.page", { current: String(pagination.page + 1), total: String(pagination.totalPages) })}
        </span>
        <div className="flex gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => pagination.setPage(pagination.page - 1)}
            disabled={pagination.page === 0}
          >
            <ChevronLeft className="h-4 w-4" />
            {t("common.previous")}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => pagination.setPage(pagination.page + 1)}
            disabled={pagination.page >= pagination.totalPages - 1}
          >
            {t("common.next")}
            <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </div>
  );
}
