"use client";

import { useState, useEffect, useCallback } from "react";
import { useMutation } from "@tanstack/react-query";
import { authService } from "@/lib/services";
import { useTranslation } from "@/i18n/i18n-provider";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { CheckCircle2, XCircle, Loader2, RefreshCw, ExternalLink, ShieldCheck } from "lucide-react";
import { getApiUrl } from "@/lib/config";
import { Token } from "@/types";

type ConnectionStatus = "checking" | "ok" | "error";

export default function LoginPage() {
  const { t } = useTranslation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>("checking");
  const [backendVersion, setBackendVersion] = useState<string>("");
  const [dbStatus, setDbStatus] = useState<string>("");
  // Paso 2 del login cuando el usuario tiene doble factor
  const [twoFactorToken, setTwoFactorToken] = useState<string | null>(null);
  const [code, setCode] = useState("");

  const checkConnection = useCallback(async () => {
    setConnectionStatus("checking");
    setBackendVersion("");
    setDbStatus("");
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);
    try {
      const res = await fetch(`${getApiUrl()}/api/health`, {
        signal: controller.signal,
        cache: "no-store",
      });
      clearTimeout(timer);
      if (res.ok) {
        const data = await res.json();
        setConnectionStatus("ok");
        if (data.version) setBackendVersion(data.version);
        if (data.db) setDbStatus(data.db);
      } else {
        setConnectionStatus("error");
      }
    } catch {
      clearTimeout(timer);
      setConnectionStatus("error");
    }
  }, []);

  useEffect(() => {
    checkConnection();
  }, [checkConnection]);

  const startSession = (data: Token) => {
    localStorage.setItem("access_token", data.access_token);
    localStorage.setItem("refresh_token", data.refresh_token);
    window.location.href = "/devices";
  };

  const loginMutation = useMutation({
    mutationFn: () => authService.login(username, password),
    onSuccess: (data) => {
      if (data.two_factor_required) {
        setTwoFactorToken(data.two_factor_token);
        setCode("");
        return;
      }
      startSession(data);
    },
    onError: (err: any) => {
      if (!err.response) {
        // Network error, CORS, or backend unreachable
        setConnectionStatus("error");
        setError(t("login.networkError"));
      } else if (err.response.data?.detail === "no_tenant") {
        setError(t("login.noTenant"));
      } else if (err.response.status === 401 || err.response.status === 422) {
        setError(t("login.invalidCredentials"));
      } else {
        setError(t("login.serverError").replace("{status}", String(err.response.status)));
      }
    },
  });

  const twoFactorMutation = useMutation({
    mutationFn: () => authService.loginTwoFactor(twoFactorToken ?? "", code.replace(/\s/g, "")),
    onSuccess: startSession,
    onError: (err: any) => {
      setCode("");
      if (!err.response) {
        setConnectionStatus("error");
        setError(t("login.networkError"));
      } else if (err.response.data?.detail === "two_factor_unavailable") {
        setError(t("login.twoFactorUnavailable"));
      } else if (err.response.data?.detail === "no_tenant") {
        setError(t("login.noTenant"));
      } else if (err.response.status === 401 || err.response.status === 422) {
        setError(t("login.invalidCode"));
      } else {
        setError(t("login.serverError").replace("{status}", String(err.response.status)));
      }
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    loginMutation.mutate();
  };

  const handleTwoFactorSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    twoFactorMutation.mutate();
  };

  const backToPassword = () => {
    setTwoFactorToken(null);
    setCode("");
    setPassword("");
    setError("");
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-background">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle>{t("login.title")}</CardTitle>
          <CardDescription>{t("login.subtitle")}</CardDescription>
        </CardHeader>
        <CardContent>
          {twoFactorToken ? (
          <form onSubmit={handleTwoFactorSubmit} className="space-y-4">
            <div className="flex items-start gap-2">
              <ShieldCheck className="h-5 w-5 text-primary flex-shrink-0 mt-0.5" />
              <div>
                <p className="font-medium">{t("login.twoFactorTitle")}</p>
                <p className="text-sm text-muted-foreground">{t("login.twoFactorPrompt")}</p>
              </div>
            </div>
            <div className="space-y-2">
              <Label htmlFor="code">{t("login.twoFactorCode")}</Label>
              <Input
                id="code"
                inputMode="numeric"
                autoComplete="one-time-code"
                autoFocus
                maxLength={7}
                placeholder="123456"
                className="text-center text-lg tracking-[0.4em] font-mono"
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/[^\d ]/g, ""))}
                required
                disabled={twoFactorMutation.isPending}
              />
            </div>
            {error && <p className="text-destructive text-sm">{error}</p>}
            <div className="flex gap-2">
              <Button type="button" variant="outline" onClick={backToPassword} disabled={twoFactorMutation.isPending}>
                {t("login.back")}
              </Button>
              <Button
                type="submit"
                className="flex-1"
                disabled={twoFactorMutation.isPending || code.replace(/\s/g, "").length < 6}
              >
                {twoFactorMutation.isPending ? t("login.verifying") : t("login.verify")}
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">{t("login.lostDevice")}</p>
          </form>
          ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="username">{t("login.username")}</Label>
              <Input
                id="username"
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                disabled={loginMutation.isPending}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="password">{t("login.password")}</Label>
              <Input
                id="password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                disabled={loginMutation.isPending}
              />
            </div>
            {error && <p className="text-destructive text-sm">{error}</p>}
            <Button
              type="submit"
              className="w-full"
              disabled={loginMutation.isPending}
            >
              {loginMutation.isPending ? t("login.signingIn") : t("login.signIn")}
            </Button>
          </form>
          )}

          {/* Connection Status */}
          <div className="mt-4 pt-4 border-t space-y-2">
            {connectionStatus === "checking" && (
              <div className="flex items-center gap-2 text-muted-foreground text-sm">
                <Loader2 className="h-4 w-4 animate-spin flex-shrink-0" />
                <span>{t("login.checkingBackend")}</span>
              </div>
            )}

            {connectionStatus === "ok" && (
              <div className="flex items-start gap-2 text-sm">
                <CheckCircle2 className="h-4 w-4 text-green-600 dark:text-green-400 flex-shrink-0 mt-0.5" />
                <div className="min-w-0">
                  <span className="text-green-600 dark:text-green-400">{t("login.backendOk")}</span>
                  {backendVersion && (
                    <span className="text-muted-foreground ml-1.5 text-xs">v{backendVersion}</span>
                  )}
                  {dbStatus === "error" && (
                    <span className="text-destructive ml-1.5 text-xs">· DB error</span>
                  )}
                </div>
              </div>
            )}

            {connectionStatus === "error" && (
              <div className="space-y-2">
                <div className="flex items-start gap-2 text-sm">
                  <XCircle className="h-4 w-4 text-destructive flex-shrink-0 mt-0.5" />
                  <div className="min-w-0">
                    <span className="text-destructive">{t("login.backendUnreachable")}</span>
                    <p className="text-xs text-muted-foreground font-mono break-all">{getApiUrl()}</p>
                  </div>
                </div>

                <div className="flex gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={checkConnection}
                    className="flex-1 gap-1.5"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    {t("login.retryConnection")}
                  </Button>
                  {/* Abre el backend en otra pestana: ahi se acepta el certificado autofirmado */}
                  <Button variant="outline" size="sm" asChild className="flex-1 gap-1.5">
                    <a href={`${getApiUrl()}/api/health`} target="_blank" rel="noopener noreferrer">
                      <ExternalLink className="h-3.5 w-3.5" />
                      {t("login.openApiDocs")}
                    </a>
                  </Button>
                </div>

                {getApiUrl().startsWith("https://") && (
                  <p className="text-xs text-muted-foreground bg-muted px-3 py-2 rounded-md">
                    {t("login.sslHint")}
                  </p>
                )}
              </div>
            )}
          </div>

          {/* Author info */}
          <div className="mt-4 pt-3 border-t text-center">
            <p className="text-xs text-muted-foreground">
              Creado por Brian Schmidt{" "}
              <a
                href="mailto:brians444@gmail.com"
                className="hover:text-foreground transition-colors"
              >
                brians444@gmail.com
              </a>
            </p>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
