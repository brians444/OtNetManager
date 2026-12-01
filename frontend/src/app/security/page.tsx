"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import QRCode from "qrcode";
import { ShieldCheck, ShieldOff, Smartphone, LifeBuoy, AlertTriangle } from "lucide-react";
import { markTwoFactorConfigured } from "@/components/auth-guard";
import { authService } from "@/lib/services";
import { useTranslation } from "@/i18n/i18n-provider";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { TwoFactorSetup } from "@/types";

const onlyDigits = (value: string) => value.replace(/\D/g, "").slice(0, 6);

function errorMessage(err: any, t: (key: string) => string): string {
  if (err?.response?.data?.detail === "two_factor_unavailable") return t("login.twoFactorUnavailable");
  if (err?.response?.data?.detail === "two_factor_required_by_role") return t("security.requiredCannotDisable");
  if (err?.response?.status === 400) return t("security.invalidCode");
  return t("security.genericError");
}

export default function SecurityPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [setup, setSetup] = useState<TwoFactorSetup | null>(null);
  const [qrDataUrl, setQrDataUrl] = useState<string>("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");

  const { data: me, isLoading } = useQuery({
    queryKey: ["me"],
    queryFn: () => authService.getMe(),
  });

  // El QR se genera en el navegador: el secreto no sale del servidor hacia
  // ningun servicio externo (y funciona sin internet).
  useEffect(() => {
    if (!setup) {
      setQrDataUrl("");
      return;
    }
    let cancelled = false;
    QRCode.toDataURL(setup.otpauth_uri, { margin: 1, width: 220 })
      .then((url) => { if (!cancelled) setQrDataUrl(url); })
      .catch(() => { if (!cancelled) setQrDataUrl(""); });
    return () => { cancelled = true; };
  }, [setup]);

  const done = () => {
    setSetup(null);
    setCode("");
    setError("");
    queryClient.invalidateQueries({ queryKey: ["me"] });
    queryClient.invalidateQueries({ queryKey: ["users"] });
  };

  const setupMutation = useMutation({
    mutationFn: () => authService.setupTwoFactor(),
    onSuccess: (data) => {
      setSetup(data);
      setCode("");
      setError("");
    },
    onError: (err) => setError(errorMessage(err, t)),
  });

  const enableMutation = useMutation({
    mutationFn: () => authService.enableTwoFactor(code),
    onSuccess: () => {
      markTwoFactorConfigured();
      done();
    },
    onError: (err) => { setCode(""); setError(errorMessage(err, t)); },
  });

  const disableMutation = useMutation({
    mutationFn: () => authService.disableTwoFactor(code),
    onSuccess: done,
    onError: (err) => { setCode(""); setError(errorMessage(err, t)); },
  });

  if (isLoading || !me) {
    return <div className="min-h-screen flex items-center justify-center">{t("common.loading")}</div>;
  }

  const codeInput = (id: string, pending: boolean) => (
    <div className="space-y-2 max-w-xs">
      <Label htmlFor={id}>{t("security.codeLabel")}</Label>
      <Input
        id={id}
        inputMode="numeric"
        autoComplete="one-time-code"
        placeholder="123456"
        className="text-center text-lg tracking-[0.4em] font-mono"
        value={code}
        onChange={(e) => setCode(onlyDigits(e.target.value))}
        disabled={pending}
      />
    </div>
  );

  return (
    <div className="min-h-screen bg-background">
      <div className="container mx-auto p-6 max-w-3xl space-y-6">
        <div>
          <h1 className="text-3xl font-bold">{t("security.title")}</h1>
          <p className="text-muted-foreground">{me.username}</p>
        </div>

        {me.two_factor_required && !me.totp_enabled && (
          <div className="flex items-start gap-2 rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-200">
            <AlertTriangle className="h-4 w-4 flex-shrink-0 mt-0.5" />
            <span>{t("security.requiredBanner")}</span>
          </div>
        )}

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-4">
              <CardTitle className="flex items-center gap-2">
                <Smartphone className="h-5 w-5" />
                {t("security.twoFactorTitle")}
              </CardTitle>
              {me.totp_enabled ? (
                <Badge className="gap-1"><ShieldCheck className="h-3.5 w-3.5" />{t("security.active")}</Badge>
              ) : (
                <Badge variant="outline" className="gap-1"><ShieldOff className="h-3.5 w-3.5" />{t("security.inactive")}</Badge>
              )}
            </div>
            <CardDescription>{t("security.twoFactorDescription")}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {!me.totp_enabled && !setup && (
              <Button onClick={() => setupMutation.mutate()} disabled={setupMutation.isPending}>
                {t("security.enable")}
              </Button>
            )}

            {!me.totp_enabled && setup && (
              <form
                className="space-y-4"
                onSubmit={(e) => { e.preventDefault(); setError(""); enableMutation.mutate(); }}
              >
                <ol className="list-decimal pl-5 space-y-1 text-sm">
                  <li>{t("security.step1")}</li>
                  <li>{t("security.step2")}</li>
                  <li>{t("security.step3")}</li>
                </ol>
                <div className="flex flex-col sm:flex-row gap-6 items-start">
                  {qrDataUrl && (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={qrDataUrl}
                      alt={t("security.qrAlt")}
                      width={220}
                      height={220}
                      className="rounded-md border bg-white p-2"
                    />
                  )}
                  <div className="space-y-2 min-w-0">
                    <p className="text-sm text-muted-foreground">{t("security.manualEntry")}</p>
                    <code className="block font-mono text-sm break-all bg-muted px-3 py-2 rounded-md select-all">
                      {setup.secret.match(/.{1,4}/g)?.join(" ")}
                    </code>
                  </div>
                </div>
                {codeInput("enable-code", enableMutation.isPending)}
                {error && <p className="text-destructive text-sm">{error}</p>}
                <div className="flex gap-2">
                  <Button type="submit" disabled={enableMutation.isPending || code.length < 6}>
                    {t("security.confirm")}
                  </Button>
                  <Button type="button" variant="outline" onClick={() => { setSetup(null); setCode(""); setError(""); }}>
                    {t("common.cancel")}
                  </Button>
                </div>
              </form>
            )}

            {me.totp_enabled && me.two_factor_required && (
              <p className="text-sm text-muted-foreground">{t("security.requiredCannotDisable")}</p>
            )}

            {me.totp_enabled && !me.two_factor_required && (
              <form
                className="space-y-4"
                onSubmit={(e) => { e.preventDefault(); setError(""); disableMutation.mutate(); }}
              >
                <p className="text-sm">{t("security.disableHint")}</p>
                {codeInput("disable-code", disableMutation.isPending)}
                {error && <p className="text-destructive text-sm">{error}</p>}
                <Button
                  type="submit"
                  variant="destructive"
                  disabled={disableMutation.isPending || code.length < 6}
                >
                  {t("security.disable")}
                </Button>
              </form>
            )}

            {!setup && !me.totp_enabled && error && <p className="text-destructive text-sm">{error}</p>}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <LifeBuoy className="h-5 w-5" />
              {t("security.recoveryTitle")}
            </CardTitle>
            <CardDescription>{t("security.recoveryDescription")}</CardDescription>
          </CardHeader>
          <CardContent>
            <ol className="list-decimal pl-5 space-y-2 text-sm">
              <li>{t("security.recoveryAdmin")}</li>
              <li>
                {t("security.recoveryServer")}{" "}
                <code className="font-mono bg-muted px-1.5 py-0.5 rounded">reset-2fa.bat {me.username}</code>
              </li>
            </ol>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
