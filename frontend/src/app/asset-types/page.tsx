"use client";

import { useQuery } from "@tanstack/react-query";
import { assetTypeService } from "@/lib/services";
import { AssetType } from "@/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Plus, Trash2, Edit } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "@/i18n/i18n-provider";
import { FilterButton, FilterPanel, ListPagination, NoMatches } from "@/components/list-filters";
import { useListFilters, type FilterField } from "@/lib/list-filters";

const FILTER_FIELDS: FilterField<AssetType>[] = [
  { key: "name", label: "Nombre", type: "text", value: (row) => row.name },
  { key: "description", label: "Descripción", type: "text", value: (row) => row.description },
];

export default function AssetTypesPage() {
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [showEditModal, setShowEditModal] = useState(false);
  const [selectedAssetType, setSelectedAssetType] = useState<AssetType | null>(null);
  const [formData, setFormData] = useState({ name: "", description: "" });

  const { t } = useTranslation();

  const { data: assetTypes, isLoading, refetch } = useQuery({
    queryKey: ["asset-types"],
    queryFn: () => assetTypeService.getAssetTypes(),
  });

  const list = useListFilters(assetTypes, FILTER_FIELDS);

  const handleCreate = () => {
    setFormData({ name: "", description: "" });
    setSelectedAssetType(null);
    setShowCreateModal(true);
  };

  const handleEdit = (assetType: AssetType) => {
    setFormData({ name: assetType.name, description: assetType.description || "" });
    setSelectedAssetType(assetType);
    setShowEditModal(true);
  };

  const handleSubmit = async () => {
    try {
      if (selectedAssetType) {
        await assetTypeService.updateAssetType(selectedAssetType.id, formData);
      } else {
        await assetTypeService.createAssetType(formData);
      }
      setShowCreateModal(false);
      setShowEditModal(false);
      refetch();
    } catch (error) {
      alert("Error al guardar el tipo de dispositivo");
    }
  };

  const handleDelete = async (id: number) => {
    if (confirm(t("assetTypes.confirmDelete"))) {
      try {
        await assetTypeService.deleteAssetType(id);
        refetch();
      } catch (error) {
        alert("Error al eliminar el tipo de dispositivo");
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
          <h1 className="text-3xl font-bold">{t("assetTypes.title")}</h1>
          <div className="flex gap-2">
            <FilterButton count={list.activeCount} onClick={list.toggleFilters} />
            <Button onClick={handleCreate}>
              <Plus className="mr-2 h-4 w-4" /> {t("assetTypes.addType")}
            </Button>
          </div>
        </div>

        <FilterPanel list={list} />

        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("common.name")}</TableHead>
              <TableHead>{t("common.description")}</TableHead>
              <TableHead className="text-right">{t("common.actions")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {list.pagination.rows.map((assetType) => (
              <TableRow key={assetType.id}>
                <TableCell className="font-medium">{assetType.name}</TableCell>
                <TableCell>{assetType.description || "-"}</TableCell>
                <TableCell className="text-right">
                  <div className="flex gap-2 justify-end">
                    <Button size="sm" variant="outline" onClick={() => handleEdit(assetType)}>
                      <Edit className="h-3 w-3" />
                    </Button>
                    <Button size="sm" variant="destructive" onClick={() => handleDelete(assetType.id)}>
                      <Trash2 className="h-3 w-3" />
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>

        <NoMatches list={list} />
        <ListPagination pagination={list.pagination} />

        {assetTypes?.length === 0 && (
          <div className="text-center py-12">
            <p className="text-muted-foreground">{t("assetTypes.noTypes")}</p>
          </div>
        )}

        {(showCreateModal || showEditModal) && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">
                {selectedAssetType ? t("assetTypes.editType") : t("assetTypes.newType")}
              </h2>
              <div className="space-y-4">
                <div>
                  <label className="text-sm font-medium">{t("common.name")} *</label>
                  <Input
                    value={formData.name}
                    onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">{t("common.description")}</label>
                  <Input
                    value={formData.description}
                    onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                  />
                </div>
                <div className="flex gap-2 justify-end">
                  <Button variant="outline" onClick={() => { setShowCreateModal(false); setShowEditModal(false); }}>
                    {t("common.cancel")}
                  </Button>
                  <Button onClick={handleSubmit}>
                    {selectedAssetType ? t("common.update") : t("common.create")}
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
