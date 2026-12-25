import { describe, expect, it } from "vitest";
import { buildWebhookPayload, describeBulkResult } from "@/lib/webhook-form";
import { WebhookConfigCreate } from "@/types";

const form = (secret: string | null | undefined): WebhookConfigCreate => ({
  name: "siem",
  url: "http://siem/hook",
  events: ["device.created"],
  enabled: true,
  secret,
});

describe("buildWebhookPayload", () => {
  it("al crear, un secreto vacio se manda como null", () => {
    expect(buildWebhookPayload(form(""), false)).toMatchObject({ secret: null });
    expect(buildWebhookPayload(form("   "), false)).toMatchObject({ secret: null });
    expect(buildWebhookPayload(form("s3cr3t"), false)).toMatchObject({ secret: "s3cr3t" });
  });

  it("al editar sin escribir nada, no manda el secreto (se conserva)", () => {
    const payload = buildWebhookPayload(form(""), true);
    expect(payload).not.toHaveProperty("secret");
    expect(payload).toMatchObject({ name: "siem", enabled: true });
  });

  it("al editar con un secreto nuevo, lo manda", () => {
    expect(buildWebhookPayload(form("otro"), true)).toMatchObject({ secret: "otro" });
  });

  it("al pedir quitarlo, manda null aunque haya algo escrito", () => {
    expect(buildWebhookPayload(form("otro"), true, true)).toMatchObject({ secret: null });
  });
});

describe("describeBulkResult", () => {
  const base = { total: 3, webhooks: 1, sent: 3, errors: 0, unreachable: [] as string[] };

  it("todo enviado es un exito", () => {
    expect(describeBulkResult(base)).toEqual({
      tone: "success", text: "Se enviaron los 3 dispositivos a 1 webhook.",
    });
  });

  it("con errores avisa cuantos fallaron y que webhook se abandono", () => {
    const msg = describeBulkResult({ ...base, webhooks: 2, sent: 1, errors: 2, unreachable: ["Zabbix"] });
    expect(msg.tone).toBe("warning");
    expect(msg.text).toBe(
      "Se enviaron 1 de 3 dispositivos a 2 webhooks; 2 con errores. Se dejó de intentar con Zabbix porque no respondía.",
    );
  });

  it("sin webhooks suscriptos no dice que envio algo", () => {
    const msg = describeBulkResult({ ...base, webhooks: 0, sent: 0 });
    expect(msg.tone).toBe("warning");
    expect(msg.text).toContain("ningún webhook habilitado");
  });
});
