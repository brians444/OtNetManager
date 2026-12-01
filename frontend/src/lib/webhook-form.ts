import { WebhookConfigCreate, WebhookConfigUpdate } from "@/types";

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
