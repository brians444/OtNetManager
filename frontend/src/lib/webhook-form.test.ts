import { describe, expect, it } from "vitest";
import { buildWebhookPayload } from "@/lib/webhook-form";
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
