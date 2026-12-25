"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { isAxiosError } from "axios";
import { authService } from "@/lib/services";
import { User } from "@/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { TableStyleSelector, tableStyles, useTableStyle } from "@/components/ui/table-style-selector";
import { Plus, Trash2, Edit, ShieldCheck, ShieldOff, AlertTriangle } from "lucide-react";
import { useTranslation } from "@/i18n/i18n-provider";
import { AdminGuard } from "@/components/admin-guard";

export default function UsersPage() {
  return (
    <AdminGuard>
      <UsersPageContent />
    </AdminGuard>
  );
}

/** La cuenta tambien pertenece a otra empresa: solo su dueño puede cambiarla. */
function isSharedAccount(error: unknown): boolean {
  return isAxiosError(error) && error.response?.data?.detail === "shared_account";
}

function UsersPageContent() {
  const queryClient = useQueryClient();
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [showEditModal, setShowEditModal] = useState(false);
  const [selectedUser, setSelectedUser] = useState<User | null>(null);
  const [formData, setFormData] = useState({ username: "", email: "", password: "", is_admin: false });
  const { tableStyle, setTableStyle } = useTableStyle();
  const { t } = useTranslation();

  const { data: currentUser } = useQuery({
    queryKey: ["me"],
    queryFn: () => authService.getMe(),
  });

  const { data: users, isLoading } = useQuery({
    queryKey: ["users"],
    queryFn: () => authService.getUsers(),
  });

  const handleCreate = () => {
    setFormData({ username: "", email: "", password: "", is_admin: false });
    setSelectedUser(null);
    setShowCreateModal(true);
  };

  const handleEdit = (user: User) => {
    setFormData({ username: user.username, email: user.email, password: "", is_admin: user.is_admin });
    setSelectedUser(user);
    setShowEditModal(true);
  };

  const handleSubmit = async () => {
    try {
      if (selectedUser) {
        // Update existing user
        const updateData: { username?: string; email?: string; password?: string; is_admin?: boolean } = {};
        if (formData.username !== selectedUser.username) updateData.username = formData.username;
        if (formData.email !== selectedUser.email) updateData.email = formData.email;
        if (formData.password) updateData.password = formData.password;
        if (formData.is_admin !== selectedUser.is_admin) updateData.is_admin = formData.is_admin;

        await authService.updateUser(selectedUser.id, updateData);
      } else {
        // Create new user
        await authService.register(formData.username, formData.email, formData.password, formData.is_admin);
      }
      setShowCreateModal(false);
      setShowEditModal(false);
      queryClient.invalidateQueries({ queryKey: ["users"] });
      queryClient.invalidateQueries({ queryKey: ["me"] });
    } catch (error) {
      alert(isSharedAccount(error) ? t("users.sharedAccount") : "Error al guardar el usuario");
    }
  };

  const handleResetTwoFactor = async (user: User) => {
    if (!confirm(t("users.confirmResetTwoFactor").replace("{user}", user.username))) return;
    try {
      await authService.resetTwoFactor(user.id);
      queryClient.invalidateQueries({ queryKey: ["users"] });
    } catch (error) {
      alert(isSharedAccount(error) ? t("users.sharedAccount") : "Error al quitar el doble factor");
    }
  };

  const activeAdmins = users?.filter((u) => u.is_admin && u.is_active).length ?? 0;

  const handleDelete = async (id: number) => {
    if (confirm(t("users.confirmDelete"))) {
      try {
        await authService.deleteUser(id);
        queryClient.invalidateQueries({ queryKey: ["users"] });
      } catch (error) {
        alert("Error al eliminar el usuario");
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
          <h1 className="text-3xl font-bold">{t("users.title")}</h1>
          <div className="flex gap-2">
            <TableStyleSelector value={tableStyle} onChange={setTableStyle} />
            {currentUser?.is_admin && (
              <Button onClick={handleCreate}>
                <Plus className="mr-2 h-4 w-4" /> {t("users.addUser")}
              </Button>
            )}
          </div>
        </div>

        {currentUser?.is_admin && activeAdmins === 1 && (
          <div className="mb-4 flex items-start gap-2 rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-200">
            <AlertTriangle className="h-4 w-4 flex-shrink-0 mt-0.5" />
            <span>{t("users.singleAdminWarning")}</span>
          </div>
        )}

        <div className="border rounded-md overflow-hidden">
        <Table className={tableStyles[tableStyle].tableClass}>
          <TableHeader>
            <TableRow>
              <TableHead className={tableStyles[tableStyle].cellClass}>{t("users.user")}</TableHead>
              <TableHead className={tableStyles[tableStyle].cellClass}>{t("users.email")}</TableHead>
              <TableHead className={tableStyles[tableStyle].cellClass}>{t("common.status")}</TableHead>
              <TableHead className={tableStyles[tableStyle].cellClass}>{t("common.admin")}</TableHead>
              <TableHead className={tableStyles[tableStyle].cellClass}>{t("users.twoFactor")}</TableHead>
              <TableHead className={tableStyles[tableStyle].cellClass}>{t("common.created")}</TableHead>
              <TableHead className={`text-right ${tableStyles[tableStyle].cellClass}`}>{t("common.actions")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {users?.map((user) => (
              <TableRow key={user.id} className={tableStyles[tableStyle].rowClass}>
                <TableCell className={`font-medium ${tableStyles[tableStyle].cellClass}`}>{user.username}</TableCell>
                <TableCell className={tableStyles[tableStyle].cellClass}>{user.email}</TableCell>
                <TableCell className={tableStyles[tableStyle].cellClass}>{user.is_active ? t("common.active") : t("common.inactive")}</TableCell>
                <TableCell className={tableStyles[tableStyle].cellClass}>{user.is_admin ? t("common.yes") : t("common.no")}</TableCell>
                <TableCell className={tableStyles[tableStyle].cellClass}>
                  {user.totp_enabled ? (
                    <span className="inline-flex items-center gap-1 text-green-700 dark:text-green-400">
                      <ShieldCheck className="h-3.5 w-3.5" />{t("common.yes")}
                    </span>
                  ) : user.two_factor_required ? (
                    <span className="inline-flex items-center gap-1 text-amber-700 dark:text-amber-400" title={t("users.twoFactorPendingHint")}>
                      <ShieldOff className="h-3.5 w-3.5" />{t("users.twoFactorPending")}
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-muted-foreground">
                      <ShieldOff className="h-3.5 w-3.5" />{t("common.no")}
                    </span>
                  )}
                </TableCell>
                <TableCell className={tableStyles[tableStyle].cellClass}>{user.created_at ? new Date(user.created_at).toLocaleDateString() : "-"}</TableCell>
                <TableCell className={`text-right ${tableStyles[tableStyle].cellClass}`}>
                  <div className="flex gap-2 justify-end">
                    {/* Show edit button if admin OR if it's the current user */}
                    {(currentUser?.is_admin || currentUser?.id === user.id) && (
                      <Button size="sm" variant="outline" onClick={() => handleEdit(user)}>
                        <Edit className="h-3 w-3" />
                      </Button>
                    )}
                    {/* Recuperacion: quitar el doble factor de otro usuario */}
                    {currentUser?.is_admin && currentUser?.id !== user.id && user.totp_enabled && (
                      <Button
                        size="sm"
                        variant="outline"
                        title={t("users.resetTwoFactor")}
                        onClick={() => handleResetTwoFactor(user)}
                      >
                        <ShieldOff className="h-3 w-3" />
                      </Button>
                    )}
                    {/* Show delete button only for admins and not for themselves */}
                    {currentUser?.is_admin && currentUser?.id !== user.id && (
                      <Button size="sm" variant="destructive" onClick={() => handleDelete(user.id)}>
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

        {showCreateModal && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">{t("users.newUser")}</h2>
              <div className="space-y-4">
                <div>
                  <label className="text-sm font-medium">{t("users.user")} *</label>
                  <Input
                    value={formData.username}
                    onChange={(e) => setFormData({ ...formData, username: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">{t("users.email")} *</label>
                  <Input
                    type="email"
                    value={formData.email}
                    onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">{t("users.password")} *</label>
                  <Input
                    type="password"
                    value={formData.password}
                    onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                    required
                  />
                </div>
                <div className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    id="is_admin"
                    checked={formData.is_admin}
                    onChange={(e) => setFormData({ ...formData, is_admin: e.target.checked })}
                  />
                  <label htmlFor="is_admin" className="text-sm">{t("users.isAdmin")}</label>
                </div>
                <div className="flex gap-2 justify-end">
                  <Button variant="outline" onClick={() => setShowCreateModal(false)}>
                    {t("common.cancel")}
                  </Button>
                  <Button onClick={handleSubmit}>
                    {t("common.create")}
                  </Button>
                </div>
              </div>
            </div>
          </div>
        )}

        {showEditModal && selectedUser && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">{t("users.editUser")}</h2>
              <div className="space-y-4">
                <div>
                  <label className="text-sm font-medium">{t("users.user")}</label>
                  <Input
                    value={formData.username}
                    onChange={(e) => setFormData({ ...formData, username: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">{t("users.email")}</label>
                  <Input
                    type="email"
                    value={formData.email}
                    onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">{t("users.newPassword")}</label>
                  <Input
                    type="password"
                    value={formData.password}
                    onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                    placeholder={t("users.newPasswordHint")}
                  />
                </div>
                {/* Only admins can change admin status */}
                {currentUser?.is_admin && (
                  <div className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      id="edit_is_admin"
                      checked={formData.is_admin}
                      onChange={(e) => setFormData({ ...formData, is_admin: e.target.checked })}
                    />
                    <label htmlFor="edit_is_admin" className="text-sm">{t("users.isAdmin")}</label>
                  </div>
                )}
                <div className="flex gap-2 justify-end">
                  <Button variant="outline" onClick={() => setShowEditModal(false)}>
                    {t("common.cancel")}
                  </Button>
                  <Button onClick={handleSubmit}>
                    {t("common.update")}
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
