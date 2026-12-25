import { afterEach, describe, expect, it } from "vitest";
import { clearSession, hasStoredToken, hasUsableSession } from "@/lib/session";
import { fakeJwt } from "@/test/tokens";

afterEach(() => localStorage.clear());

describe("hasUsableSession", () => {
  it("es falsa sin tokens", () => {
    expect(hasUsableSession()).toBe(false);
  });

  it("acepta un access token vigente", () => {
    localStorage.setItem("access_token", fakeJwt(600));
    expect(hasUsableSession()).toBe(true);
  });

  it("acepta un access vencido si el refresh sigue vigente", () => {
    localStorage.setItem("access_token", fakeJwt(-60));
    localStorage.setItem("refresh_token", fakeJwt(3600));
    expect(hasUsableSession()).toBe(true);
  });

  it("rechaza cuando ambos tokens vencieron", () => {
    localStorage.setItem("access_token", fakeJwt(-60));
    localStorage.setItem("refresh_token", fakeJwt(-1));
    expect(hasUsableSession()).toBe(false);
  });

  it.each([
    ["basura", "no-es-un-jwt"],
    ["payload no JSON", "a.bm9qc29u.c"],
    ["exp no numerico", `a.${btoa(JSON.stringify({ exp: "mañana" }))}.c`],
    ["sin exp", `a.${btoa(JSON.stringify({ sub: "x" }))}.c`],
  ])("rechaza un token invalido (%s)", (_name, token) => {
    localStorage.setItem("access_token", token);
    expect(hasUsableSession()).toBe(false);
  });
});

describe("hasStoredToken / clearSession", () => {
  it("detecta el access token y lo borra junto con el refresh", () => {
    localStorage.setItem("access_token", fakeJwt(600));
    localStorage.setItem("refresh_token", fakeJwt(3600));
    localStorage.setItem("theme", "dark");
    expect(hasStoredToken()).toBe(true);

    clearSession();
    expect(hasStoredToken()).toBe(false);
    expect(localStorage.getItem("refresh_token")).toBeNull();
    expect(localStorage.getItem("theme")).toBe("dark");
  });
});
