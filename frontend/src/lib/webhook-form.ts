import { WebhookBulkResult, WebhookConfigCreate, WebhookConfigUpdate } from "@/types";

/**
 * Arma el cuerpo a enviar desde el formulario de webhooks.
 *
 * La API nunca devuelve el secreto HMAC, así que al editar el campo arranca
 * vacío. Vacío significa "conservar el actual": el campo se omite. Para
 * borrarlo hay que pedirlo explícitamente (`removeSecret`).
 */
export function buildWebhookPayload(
  form: WebhookConfigCreate,
  isEdit: boolean,
  removeSecret = false,
): WebhookConfigCreate | WebhookConfigUpdate {
  const secret = form.secret?.trim() ? form.secret : null;
  if (!isEdit) return { ...form, secret };

  const { secret: _omit, ...rest } = form;
  if (removeSecret) return { ...rest, secret: null };
  if (secret) return { ...rest, secret };
  return rest;
}

export type BulkMessage = { tone: "success" | "warning"; text: string };

/** Texto del resultado de "Enviar todos" a partir de lo que devolvio el backend. */
export function describeBulkResult(r: WebhookBulkResult): BulkMessage {
  if (r.webhooks === 0) {
    return {
      tone: "warning",
      text: "No se envió nada: ningún webhook habilitado tiene marcado el evento \"Dispositivo creado\".",
    };
  }
  const targets = r.webhooks === 1 ? "1 webhook" : `${r.webhooks} webhooks`;
  if (r.errors === 0) {
    return { tone: "success", text: `Se enviaron los ${r.sent} dispositivos a ${targets}.` };
  }
  let text = `Se enviaron ${r.sent} de ${r.total} dispositivos a ${targets}; ${r.errors} con errores.`;
  if (r.unreachable.length > 0) {
    text += ` Se dejó de intentar con ${r.unreachable.join(", ")} porque no respondía.`;
  }
  return { tone: "warning", text };
}
