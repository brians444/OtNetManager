"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { roleService, authService, locationService } from "@/lib/services";
import { Role, Permission, Location, RoleCreate, RoleUpdate } from "@/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { TableStyleSelector, tableStyles, useTableStyle } from "@/components/ui/table-style-selector";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Plus, Pencil, Trash2, Shield, ShieldCheck, Users, KeyRound, X, MapPin } from "lucide-react";
import { useTranslation } from "@/i18n/i18n-provider";
import { AdminGuard } from "@/components/admin-guard";

const CATEGORY_LABEL_KEYS: Record<string, string> = {
  device: "roles.categories.devices",
  subnet: "roles.categories.subnets",
  user: "roles.categories.users",
  credential: "roles.categories.credentials",
  config: "roles.categories.config",
  audit: "roles.categories.audit",
  data: "roles.categories.data",
  network: "roles.categories.network",
  admin: "roles.categories.admin",
  location: "roles.categories.locations",
  alert: "roles.categories.alerts",
};

const CATEGORY_COLORS: Record<string, string> = {
  device: "bg-blue-500/15 text-blue-700 border-blue-300",
  subnet: "bg-green-500/15 text-green-700 border-green-300",
  user: "bg-purple-500/15 text-purple-700 border-purple-300",
  credential: "bg-yellow-500/15 text-yellow-700 border-yellow-300",
  config: "bg-gray-500/15 text-gray-700 border-gray-300",
  audit: "bg-orange-500/15 text-orange-700 border-orange-300",
  data: "bg-teal-500/15 text-teal-700 border-teal-300",
  network: "bg-cyan-500/15 text-cyan-700 border-cyan-300",
  admin: "bg-red-500/15 text-red-700 border-red-300",
  location: "bg-indigo-500/15 text-indigo-700 border-indigo-300",
  alert: "bg-rose-500/15 text-rose-700 border-rose-300",
};

type Tab = "roles" | "assign" | "locations";

export default function RolesPage() {
  return (
    <AdminGuard>
      <RolesPageContent />
    </AdminGuard>
  );
}

function RolesPageContent() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState<Tab>("roles");
  const [showCreateDialog, setShowCreateDialog] = useState(false);
  const [editingRole, setEditingRole] = useState<Role | null>(null);
  const [showDeleteDialog, setShowDeleteDialog] = useState<Role | null>(null);
  const [showAssignDialog, setShowAssignDialog] = useState<{ userId: number; username: string } | null>(null);
  const [showLocationDialog, setShowLocationDialog] = useState<{ userId: number; username: string } | null>(null);

  // Form state
  const [formName, setFormName] = useState("");
  const [formDescription, setFormDescription] = useState("");
  const [formPermissions, setFormPermissions] = useState<number[]>([]);
  const [formRequireTwoFactor, setFormRequireTwoFactor] = useState(false);
  const [assignRoleIds, setAssignRoleIds] = useState<number[]>([]);
  const [assignLocationIds, setAssignLocationIds] = useState<number[]>([]);

  const [error, setError] = useState("");
  const { tableStyle, setTableStyle } = useTableStyle();

  // Queries
  const { data: roles, isLoading: rolesLoading } = useQuery({
    queryKey: ["roles"],
    queryFn: () => roleService.getRoles(),
  });

  const { data: permissions } = useQuery({
    queryKey: ["permissions"],
    queryFn: () => roleService.getPermissions(),
  });

  const { data: users } = useQuery({
    queryKey: ["users"],
    queryFn: () => authService.getUsers(),
  });

  const { data: allLocations } = useQuery({
    queryKey: ["locations"],
    queryFn: () => locationService.getLocations(),
  });

  // Mutations
  const createMutation = useMutation({
    mutationFn: (data: RoleCreate) => roleService.createRole(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["roles"] });
      setShowCreateDialog(false);
      resetForm();
    },
    onError: (err: any) => {
      setError(err.response?.data?.detail || "Error al crear rol");
    },
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: RoleUpdate }) => roleService.updateRole(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["roles"] });
      setEditingRole(null);
      resetForm();
    },
    onError: (err: any) => {
      setError(err.response?.data?.detail || "Error al actualizar rol");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: number) => roleService.deleteRole(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["roles"] });
      setShowDeleteDialog(null);
    },
    onError: (err: any) => {
      setError(err.response?.data?.detail || "Error al eliminar rol");
    },
  });

  const assignMutation = useMutation({
    mutationFn: ({ userId, roleIds }: { userId: number; roleIds: number[] }) =>
      roleService.assignUserRoles(userId, roleIds),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      queryClient.invalidateQueries({ queryKey: ["user-roles"] });
      setShowAssignDialog(null);
    },
    onError: (err: any) => {
      setError(err.response?.data?.detail || "Error al asignar roles");
    },
  });

  const assignLocationMutation = useMutation({
    mutationFn: ({ userId, locationIds }: { userId: number; locationIds: number[] }) =>
      roleService.assignUserLocations(userId, locationIds),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      queryClient.invalidateQueries({ queryKey: ["user-locations"] });
      setShowLocationDialog(null);
    },
    onError: (err: any) => {
      setError(err.response?.data?.detail || "Error al asignar ubicaciones");
    },
  });

  const resetForm = () => {
    setFormName("");
    setFormDescription("");
    setFormPermissions([]);
    setFormRequireTwoFactor(false);
    setError("");
  };

  const openCreate = () => {
    resetForm();
    setShowCreateDialog(true);
  };

  const openEdit = (role: Role) => {
    setFormName(role.name);
    setFormDescription(role.description || "");
    setFormPermissions(role.permissions.map((p) => p.id));
    setFormRequireTwoFactor(role.require_two_factor);
    setError("");
    setEditingRole(role);
  };

  const openAssign = async (userId: number, username: string) => {
    setError("");
    try {
      const userWithRoles = await roleService.getUserRoles(userId);
      setAssignRoleIds(userWithRoles.roles.map((r) => r.id));
    } catch {
      setAssignRoleIds([]);
    }
    setShowAssignDialog({ userId, username });
  };

  const handleCreate = () => {
    if (!formName.trim()) {
      setError("El nombre es obligatorio");
      return;
    }
    createMutation.mutate({
      name: formName.trim(),
      description: formDescription.trim(),
      require_two_factor: formRequireTwoFactor,
      permission_ids: formPermissions,
    });
  };

  const handleUpdate = () => {
    if (!editingRole) return;
    if (!formName.trim()) {
      setError("El nombre es obligatorio");
      return;
    }
    updateMutation.mutate({
      id: editingRole.id,
      data: {
        name: formName.trim(),
        description: formDescription.trim(),
        require_two_factor: formRequireTwoFactor,
        permission_ids: formPermissions,
      },
    });
  };

  const handleAssign = () => {
    if (!showAssignDialog) return;
    assignMutation.mutate({
      userId: showAssignDialog.userId,
      roleIds: assignRoleIds,
    });
  };

  const togglePermission = (permId: number) => {
    setFormPermissions((prev) =>
      prev.includes(permId) ? prev.filter((id) => id !== permId) : [...prev, permId]
    );
  };

  const openLocationAssign = async (userId: number, username: string) => {
    setError("");
    try {
      const userWithLocs = await roleService.getUserLocations(userId);
      setAssignLocationIds(userWithLocs.locations.map((l) => l.id));
    } catch {
      setAssignLocationIds([]);
    }
    setShowLocationDialog({ userId, username });
  };

  const handleAssignLocations = () => {
    if (!showLocationDialog) return;
    assignLocationMutation.mutate({
      userId: showLocationDialog.userId,
      locationIds: assignLocationIds,
    });
  };

  const toggleAssignLocation = (locationId: number) => {
    setAssignLocationIds((prev) =>
      prev.includes(locationId) ? prev.filter((id) => id !== locationId) : [...prev, locationId]
    );
  };

  const toggleAssignRole = (roleId: number) => {
    setAssignRoleIds((prev) =>
      prev.includes(roleId) ? prev.filter((id) => id !== roleId) : [...prev, roleId]
    );
  };

  // Group permissions by category
  const permissionsByCategory = permissions?.reduce<Record<string, Permission[]>>((acc, p) => {
    const cat = p.category || "other";
    if (!acc[cat]) acc[cat] = [];
    acc[cat].push(p);
    return acc;
  }, {}) || {};

  const selectAllCategory = (category: string) => {
    const categoryPerms = permissionsByCategory[category] || [];
    const categoryPermIds = categoryPerms.map((p) => p.id);
    const allSelected = categoryPermIds.every((id) => formPermissions.includes(id));
    if (allSelected) {
      setFormPermissions((prev) => prev.filter((id) => !categoryPermIds.includes(id)));
    } else {
      setFormPermissions((prev) => Array.from(new Set([...prev, ...categoryPermIds])));
    }
  };

  const renderTwoFactorOption = () => (
    <label className="flex items-start gap-2 cursor-pointer rounded-md border px-3 py-2">
      <Checkbox
        checked={formRequireTwoFactor}
        onCheckedChange={(checked) => setFormRequireTwoFactor(checked === true)}
        className="mt-0.5"
      />
      <span>
        <span className="text-sm font-medium block">{t("roles.requireTwoFactor")}</span>
        <span className="text-xs text-muted-foreground">{t("roles.requireTwoFactorHint")}</span>
      </span>
    </label>
  );

  // Permission form used in both create and edit dialogs
  const renderPermissionSelector = () => (
    <div className="space-y-4 max-h-[400px] overflow-y-auto">
      {Object.entries(permissionsByCategory).map(([category, perms]) => {
        const categoryPermIds = perms.map((p) => p.id);
        const allSelected = categoryPermIds.every((id) => formPermissions.includes(id));
        const someSelected = categoryPermIds.some((id) => formPermissions.includes(id));

        return (
          <div key={category} className="border rounded-lg p-3">
            <div className="flex items-center gap-2 mb-2">
              <Checkbox
                checked={allSelected}
                ref={(el) => {
                  if (el) {
                    const input = el as unknown as HTMLButtonElement;
                    input.dataset.indeterminate = String(someSelected && !allSelected);
                  }
                }}
                onCheckedChange={() => selectAllCategory(category)}
              />
              <Badge variant="outline" className={CATEGORY_COLORS[category] || ""}>
                {CATEGORY_LABEL_KEYS[category] ? t(CATEGORY_LABEL_KEYS[category]) : category}
              </Badge>
              <span className="text-xs text-muted-foreground">
                ({formPermissions.filter((id) => categoryPermIds.includes(id)).length}/{perms.length})
              </span>
            </div>
            <div className="grid grid-cols-2 gap-1 ml-6">
              {perms.map((perm) => (
                <label key={perm.id} className="flex items-center gap-2 text-sm cursor-pointer hover:bg-muted/50 rounded px-1 py-0.5">
                  <Checkbox
                    checked={formPermissions.includes(perm.id)}
                    onCheckedChange={() => togglePermission(perm.id)}
                  />
                  <span>{perm.description || perm.name}</span>
                </label>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );

  return (
    <div className="min-h-screen bg-background">
      <div className="container mx-auto p-6">
        <div className="flex justify-between items-center mb-6">
          <h1 className="text-3xl font-bold">{t("roles.title")}</h1>
          <TableStyleSelector value={tableStyle} onChange={setTableStyle} />
        </div>

        {/* Tabs */}
        <div className="flex gap-2 mb-6">
          <Button
            variant={activeTab === "roles" ? "default" : "outline"}
            onClick={() => setActiveTab("roles")}
          >
            <KeyRound className="h-4 w-4 mr-2" />
            {t("roles.rolesTab")}
          </Button>
          <Button
            variant={activeTab === "assign" ? "default" : "outline"}
            onClick={() => setActiveTab("assign")}
          >
            <Users className="h-4 w-4 mr-2" />
            {t("roles.assignTab")}
          </Button>
          <Button
            variant={activeTab === "locations" ? "default" : "outline"}
            onClick={() => setActiveTab("locations")}
          >
            <MapPin className="h-4 w-4 mr-2" />
            Ubicaciones
          </Button>
        </div>

        {/* ===== ROLES TAB ===== */}
        {activeTab === "roles" && (
          <>
            <div className="flex justify-end mb-4">
              <Button onClick={openCreate}>
                <Plus className="h-4 w-4 mr-2" />
                {t("roles.newRole")}
              </Button>
            </div>

            {rolesLoading ? (
              <div className="flex items-center justify-center py-12">{t("common.loading")}</div>
            ) : (
              <div className="grid gap-4">
                {roles?.map((role) => (
                  <Card key={role.id}>
                    <CardHeader className="pb-3">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-3">
                          <CardTitle className="text-lg">{role.name}</CardTitle>
                          {role.is_system === 1 && (
                            <Badge variant="secondary">{t("roles.system")}</Badge>
                          )}
                          {role.require_two_factor && (
                            <Badge variant="outline" className="gap-1">
                              <ShieldCheck className="h-3 w-3" />{t("roles.twoFactorBadge")}
                            </Badge>
                          )}
                        </div>
                        <div className="flex gap-2">
                          <Button variant="outline" size="sm" onClick={() => openEdit(role)}>
                            <Pencil className="h-4 w-4 mr-1" />
                            {t("common.edit")}
                          </Button>
                          {role.is_system !== 1 && (
                            <Button variant="destructive" size="sm" onClick={() => setShowDeleteDialog(role)}>
                              <Trash2 className="h-4 w-4 mr-1" />
                              {t("common.delete")}
                            </Button>
                          )}
                        </div>
                      </div>
                      {role.description && (
                        <p className="text-sm text-muted-foreground mt-1">{role.description}</p>
                      )}
                    </CardHeader>
                    <CardContent>
                      <div className="flex flex-wrap gap-1.5">
                        {role.permissions.map((perm) => (
                          <Badge
                            key={perm.id}
                            variant="outline"
                            className={CATEGORY_COLORS[perm.category || ""] || ""}
                          >
                            {perm.description || perm.name}
                          </Badge>
                        ))}
                        {role.permissions.length === 0 && (
                          <span className="text-sm text-muted-foreground">{t("roles.noPermissions")}</span>
                        )}
                      </div>
                    </CardContent>
                  </Card>
                ))}
              </div>
            )}
          </>
        )}

        {/* ===== ASSIGN TAB ===== */}
        {activeTab === "assign" && (
          <div className="border rounded-md overflow-hidden">
            <Table className={tableStyles[tableStyle].tableClass}>
              <TableHeader>
                <TableRow>
                  <TableHead className={tableStyles[tableStyle].cellClass}>{t("users.user")}</TableHead>
                  <TableHead className={tableStyles[tableStyle].cellClass}>{t("users.email")}</TableHead>
                  <TableHead className={tableStyles[tableStyle].cellClass}>{t("common.admin")}</TableHead>
                  <TableHead className={tableStyles[tableStyle].cellClass}>{t("common.status")}</TableHead>
                  <TableHead className={`text-right ${tableStyles[tableStyle].cellClass}`}>{t("common.actions")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {users?.map((user) => (
                  <UserRow key={user.id} user={user} onAssign={openAssign} tableStyle={tableStyle} />
                ))}
              </TableBody>
            </Table>
          </div>
        )}

        {/* ===== LOCATIONS TAB ===== */}
        {activeTab === "locations" && (
          <div className="border rounded-md overflow-hidden">
            <Table className={tableStyles[tableStyle].tableClass}>
              <TableHeader>
                <TableRow>
                  <TableHead className={tableStyles[tableStyle].cellClass}>{t("users.user")}</TableHead>
                  <TableHead className={tableStyles[tableStyle].cellClass}>{t("users.email")}</TableHead>
                  <TableHead className={tableStyles[tableStyle].cellClass}>{t("common.admin")}</TableHead>
                  <TableHead className={tableStyles[tableStyle].cellClass}>Ubicaciones</TableHead>
                  <TableHead className={`text-right ${tableStyles[tableStyle].cellClass}`}>{t("common.actions")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {users?.map((user) => (
                  <UserLocationRow key={user.id} user={user} onAssign={openLocationAssign} tableStyle={tableStyle} />
                ))}
              </TableBody>
            </Table>
          </div>
        )}

        {/* ===== LOCATION ASSIGN DIALOG ===== */}
        <Dialog open={!!showLocationDialog} onOpenChange={(open) => !open && setShowLocationDialog(null)}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Asignar ubicaciones a: {showLocationDialog?.username || ""}</DialogTitle>
            </DialogHeader>
            <div className="space-y-3">
              {error && (
                <div className="bg-destructive/15 text-destructive px-4 py-2 rounded text-sm">{error}</div>
              )}
              <p className="text-sm text-muted-foreground">
                Sin ubicaciones asignadas = acceso a todas. Con ubicaciones asignadas = solo ve datos de esas ubicaciones.
              </p>
              {allLocations?.map((loc) => (
                <label key={loc.id} className="flex items-center gap-3 p-2 border rounded cursor-pointer hover:bg-muted/50">
                  <Checkbox
                    checked={assignLocationIds.includes(loc.id)}
                    onCheckedChange={() => toggleAssignLocation(loc.id)}
                  />
                  <div>
                    <span className="font-medium">{loc.name}</span>
                    {loc.description && (
                      <p className="text-xs text-muted-foreground">{loc.description}</p>
                    )}
                  </div>
                </label>
              ))}
              {(!allLocations || allLocations.length === 0) && (
                <p className="text-sm text-muted-foreground">No hay ubicaciones disponibles.</p>
              )}
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setShowLocationDialog(null)}>{t("common.cancel")}</Button>
              <Button onClick={handleAssignLocations} disabled={assignLocationMutation.isPending}>
                {assignLocationMutation.isPending ? "Guardando..." : "Guardar"}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {/* ===== CREATE DIALOG ===== */}
        <Dialog open={showCreateDialog} onOpenChange={setShowCreateDialog}>
          <DialogContent className="max-w-2xl">
            <DialogHeader>
              <DialogTitle>{t("roles.createRole")}</DialogTitle>
            </DialogHeader>
            <div className="space-y-4">
              {error && (
                <div className="bg-destructive/15 text-destructive px-4 py-2 rounded text-sm">{error}</div>
              )}
              <div>
                <label className="text-sm font-medium">{t("common.name")}</label>
                <Input value={formName} onChange={(e) => setFormName(e.target.value)} />
              </div>
              <div>
                <label className="text-sm font-medium">{t("common.description")}</label>
                <Input value={formDescription} onChange={(e) => setFormDescription(e.target.value)} />
              </div>
              {renderTwoFactorOption()}
              <div>
                <label className="text-sm font-medium block mb-2">{t("roles.permissions")}</label>
                {renderPermissionSelector()}
              </div>
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setShowCreateDialog(false)}>{t("common.cancel")}</Button>
              <Button onClick={handleCreate} disabled={createMutation.isPending}>
                {createMutation.isPending ? t("common.creating") : t("roles.createRole")}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {/* ===== EDIT DIALOG ===== */}
        <Dialog open={!!editingRole} onOpenChange={(open) => !open && setEditingRole(null)}>
          <DialogContent className="max-w-2xl">
            <DialogHeader>
              <DialogTitle>{t("roles.editRole")}: {editingRole?.name}</DialogTitle>
            </DialogHeader>
            <div className="space-y-4">
              {error && (
                <div className="bg-destructive/15 text-destructive px-4 py-2 rounded text-sm">{error}</div>
              )}
              <div>
                <label className="text-sm font-medium">{t("common.name")}</label>
                <Input
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                  disabled={editingRole?.is_system === 1}
                />
              </div>
              <div>
                <label className="text-sm font-medium">{t("common.description")}</label>
                <Input value={formDescription} onChange={(e) => setFormDescription(e.target.value)} />
              </div>
              {renderTwoFactorOption()}
              <div>
                <label className="text-sm font-medium block mb-2">{t("roles.permissions")}</label>
                {renderPermissionSelector()}
              </div>
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setEditingRole(null)}>{t("common.cancel")}</Button>
              <Button onClick={handleUpdate} disabled={updateMutation.isPending}>
                {updateMutation.isPending ? t("common.saving") : t("roles.saveChanges")}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {/* ===== DELETE DIALOG ===== */}
        <Dialog open={!!showDeleteDialog} onOpenChange={(open) => !open && setShowDeleteDialog(null)}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>{t("roles.deleteRole")}</DialogTitle>
            </DialogHeader>
            <p>
              {t("roles.confirmDelete", { name: showDeleteDialog?.name || "" })}
            </p>
            {error && (
              <div className="bg-destructive/15 text-destructive px-4 py-2 rounded text-sm">{error}</div>
            )}
            <DialogFooter>
              <Button variant="outline" onClick={() => setShowDeleteDialog(null)}>{t("common.cancel")}</Button>
              <Button variant="destructive" onClick={() => showDeleteDialog && deleteMutation.mutate(showDeleteDialog.id)} disabled={deleteMutation.isPending}>
                {deleteMutation.isPending ? t("common.deleting") : t("common.delete")}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {/* ===== ASSIGN DIALOG ===== */}
        <Dialog open={!!showAssignDialog} onOpenChange={(open) => !open && setShowAssignDialog(null)}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>{t("roles.assignRolesTo", { name: showAssignDialog?.username || "" })}</DialogTitle>
            </DialogHeader>
            <div className="space-y-3">
              {error && (
                <div className="bg-destructive/15 text-destructive px-4 py-2 rounded text-sm">{error}</div>
              )}
              {roles?.map((role) => (
                <label key={role.id} className="flex items-center gap-3 p-2 border rounded cursor-pointer hover:bg-muted/50">
                  <Checkbox
                    checked={assignRoleIds.includes(role.id)}
                    onCheckedChange={() => toggleAssignRole(role.id)}
                  />
                  <div>
                    <span className="font-medium">{role.name}</span>
                    {role.description && (
                      <p className="text-xs text-muted-foreground">{role.description}</p>
                    )}
                  </div>
                </label>
              ))}
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setShowAssignDialog(null)}>{t("common.cancel")}</Button>
              <Button onClick={handleAssign} disabled={assignMutation.isPending}>
                {assignMutation.isPending ? t("roles.assigning") : t("roles.saveRoles")}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </div>
    </div>
  );
}

// Separate component for user row to handle per-user role fetching
function UserRow({ user, onAssign, tableStyle }: { user: any; onAssign: (userId: number, username: string) => void; tableStyle: keyof typeof tableStyles }) {
  const { t } = useTranslation();
  const { data: userRoles } = useQuery({
    queryKey: ["user-roles", user.id],
    queryFn: () => roleService.getUserRoles(user.id),
  });

  return (
    <TableRow className={tableStyles[tableStyle].rowClass}>
      <TableCell className={`font-medium ${tableStyles[tableStyle].cellClass}`}>{user.username}</TableCell>
      <TableCell className={tableStyles[tableStyle].cellClass}>{user.email}</TableCell>
      <TableCell className={tableStyles[tableStyle].cellClass}>
        {user.is_admin ? (
          <Badge className="bg-primary">Admin</Badge>
        ) : (
          <Badge variant="outline">No</Badge>
        )}
      </TableCell>
      <TableCell className={tableStyles[tableStyle].cellClass}>
        {user.is_active ? (
          <Badge variant="outline" className="bg-green-500/15 text-green-700 border-green-300">{t("common.active")}</Badge>
        ) : (
          <Badge variant="outline" className="bg-red-500/15 text-red-700 border-red-300">{t("common.inactive")}</Badge>
        )}
      </TableCell>
      <TableCell className={`text-right ${tableStyles[tableStyle].cellClass}`}>
        <div className="flex items-center justify-end gap-2">
          <div className="flex flex-wrap gap-1">
            {userRoles?.roles.map((role) => (
              <Badge key={role.id} variant="secondary" className="text-xs">
                {role.name}
              </Badge>
            ))}
          </div>
          <Button variant="outline" size="sm" onClick={() => onAssign(user.id, user.username)}>
            <Shield className="h-4 w-4 mr-1" />
            {t("roles.rolesTab")}
          </Button>
        </div>
      </TableCell>
    </TableRow>
  );
}

// Separate component for user location row
function UserLocationRow({ user, onAssign, tableStyle }: { user: any; onAssign: (userId: number, username: string) => void; tableStyle: keyof typeof tableStyles }) {
  const { t } = useTranslation();
  const { data: userLocations } = useQuery({
    queryKey: ["user-locations", user.id],
    queryFn: () => roleService.getUserLocations(user.id),
  });

  return (
    <TableRow className={tableStyles[tableStyle].rowClass}>
      <TableCell className={`font-medium ${tableStyles[tableStyle].cellClass}`}>{user.username}</TableCell>
      <TableCell className={tableStyles[tableStyle].cellClass}>{user.email}</TableCell>
      <TableCell className={tableStyles[tableStyle].cellClass}>
        {user.is_admin ? (
          <Badge className="bg-primary">Admin</Badge>
        ) : (
          <Badge variant="outline">No</Badge>
        )}
      </TableCell>
      <TableCell className={tableStyles[tableStyle].cellClass}>
        <div className="flex flex-wrap gap-1">
          {user.is_admin ? (
            <Badge variant="outline" className="bg-blue-500/15 text-blue-700 border-blue-300">Todas (Admin)</Badge>
          ) : !userLocations?.locations || userLocations.locations.length === 0 ? (
            <Badge variant="outline" className="bg-green-500/15 text-green-700 border-green-300">Todas</Badge>
          ) : (
            userLocations.locations.map((loc) => (
              <Badge key={loc.id} variant="secondary" className="text-xs">
                {loc.name}
              </Badge>
            ))
          )}
        </div>
      </TableCell>
      <TableCell className={`text-right ${tableStyles[tableStyle].cellClass}`}>
        <Button variant="outline" size="sm" onClick={() => onAssign(user.id, user.username)}>
          <MapPin className="h-4 w-4 mr-1" />
          Asignar
        </Button>
      </TableCell>
    </TableRow>
  );
}
