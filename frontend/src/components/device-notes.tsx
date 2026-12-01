"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { deviceNoteService } from "@/lib/services";
import { DeviceNote } from "@/types";
import { Button } from "@/components/ui/button";
import { Trash2, Edit, MessageSquare, Send } from "lucide-react";
import { formatDistanceToNow } from "date-fns";
import { es, enUS } from "date-fns/locale";
import { useTranslation } from "@/i18n/i18n-provider";

interface DeviceNotesProps {
  deviceId: number;
  currentUserId: number;
  isAdmin: boolean;
  /** Puede escribir notas (permiso device_update); sin el, solo las lee */
  canWrite?: boolean;
}

export function DeviceNotes({ deviceId, currentUserId, isAdmin, canWrite = true }: DeviceNotesProps) {
  const { t, locale } = useTranslation();
  const dateLocale = locale === "es" ? es : enUS;
  const queryClient = useQueryClient();
  const [newContent, setNewContent] = useState("");
  const [editingNote, setEditingNote] = useState<DeviceNote | null>(null);
  const [editContent, setEditContent] = useState("");

  const { data: notes, isLoading } = useQuery({
    queryKey: ["device-notes", deviceId],
    queryFn: () => deviceNoteService.getNotes(deviceId),
  });

  const createMutation = useMutation({
    mutationFn: (content: string) => deviceNoteService.createNote(deviceId, { content }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["device-notes", deviceId] });
      setNewContent("");
    },
  });

  const updateMutation = useMutation({
    mutationFn: ({ noteId, content }: { noteId: number; content: string }) =>
      deviceNoteService.updateNote(noteId, { content }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["device-notes", deviceId] });
      setEditingNote(null);
      setEditContent("");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (noteId: number) => deviceNoteService.deleteNote(noteId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["device-notes", deviceId] });
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newContent.trim()) return;
    createMutation.mutate(newContent.trim());
  };

  const handleEdit = (note: DeviceNote) => {
    setEditingNote(note);
    setEditContent(note.content);
  };

  const handleEditSubmit = () => {
    if (!editingNote || !editContent.trim()) return;
    updateMutation.mutate({ noteId: editingNote.id, content: editContent.trim() });
  };

  const canModify = (note: DeviceNote) => {
    return canWrite && (note.user_id === currentUserId || isAdmin);
  };

  return (
    <div className="space-y-4">
      {/* Add note form */}
      {canWrite && (
      <form onSubmit={handleSubmit} className="flex gap-2">
        <textarea
          className="flex-1 min-h-[60px] rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          placeholder={t("notes.addNote")}
          value={newContent}
          onChange={(e) => setNewContent(e.target.value)}
        />
        <Button
          type="submit"
          size="sm"
          disabled={!newContent.trim() || createMutation.isPending}
          className="self-end"
        >
          <Send className="h-4 w-4" />
        </Button>
      </form>
      )}

      {/* Notes list */}
      {isLoading ? (
        <p className="text-muted-foreground text-sm">{t("notes.loading")}</p>
      ) : notes?.length === 0 ? (
        <div className="text-center py-6 text-muted-foreground">
          <MessageSquare className="h-8 w-8 mx-auto mb-2 opacity-50" />
          <p className="text-sm">{t("notes.noNotes")}</p>
        </div>
      ) : (
        <div className="space-y-3 max-h-[400px] overflow-y-auto">
          {notes?.map((note) => (
            <div key={note.id} className="border rounded-lg p-3">
              <div className="flex items-start justify-between gap-2">
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-sm font-medium">{note.username || t("common.system")}</span>
                    <span className="text-xs text-muted-foreground">
                      {formatDistanceToNow(new Date(note.created_at), { addSuffix: true, locale: dateLocale })}
                    </span>
                    {note.updated_at && note.updated_at !== note.created_at && (
                      <span className="text-xs text-muted-foreground">{t("notes.edited")}</span>
                    )}
                  </div>
                  {editingNote?.id === note.id ? (
                    <div className="space-y-2">
                      <textarea
                        className="w-full min-h-[60px] rounded-md border border-input bg-background px-3 py-2 text-sm"
                        value={editContent}
                        onChange={(e) => setEditContent(e.target.value)}
                      />
                      <div className="flex gap-1">
                        <Button size="sm" onClick={handleEditSubmit} disabled={updateMutation.isPending}>
                          {t("common.save")}
                        </Button>
                        <Button size="sm" variant="outline" onClick={() => setEditingNote(null)}>
                          {t("common.cancel")}
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <p className="text-sm whitespace-pre-wrap">{note.content}</p>
                  )}
                </div>
                {canModify(note) && editingNote?.id !== note.id && (
                  <div className="flex gap-1">
                    <Button size="sm" variant="ghost" className="h-7 w-7 p-0" onClick={() => handleEdit(note)}>
                      <Edit className="h-3 w-3" />
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-7 w-7 p-0 text-destructive"
                      onClick={() => {
                        if (confirm(t("notes.confirmDelete"))) {
                          deleteMutation.mutate(note.id);
                        }
                      }}
                    >
                      <Trash2 className="h-3 w-3" />
                    </Button>
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
