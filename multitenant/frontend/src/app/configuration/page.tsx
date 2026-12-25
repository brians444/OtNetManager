"use client";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Settings, Palette, PanelLeft, PanelTop, Sun, Moon, Mail, ExternalLink } from "lucide-react";
import { Label } from "@/components/ui/label";
import { useNavLayout } from "@/lib/use-nav-layout";
import { useTheme } from "@/lib/use-theme";
import { cn } from "@/lib/utils";
import { useTranslation } from "@/i18n/i18n-provider";

export default function ConfigurationPage() {
  const { t } = useTranslation();
  const { layout: navLayout, setLayout: setNavLayout } = useNavLayout();
  const { theme, setTheme } = useTheme();

  return (
    <div className="min-h-screen bg-background">
      <div className="container mx-auto p-6">
        <div className="flex items-center gap-3 mb-6">
          <Settings className="h-8 w-8" />
          <h1 className="text-3xl font-bold">{t("config.title")}</h1>
        </div>

        <Tabs defaultValue="appearance" className="space-y-6">
          <TabsList>
            <TabsTrigger value="appearance" className="flex items-center gap-2">
              <Palette className="h-4 w-4" />
              {t("config.appearance")}
            </TabsTrigger>
            <TabsTrigger value="contact" className="flex items-center gap-2">
              <Mail className="h-4 w-4" />
              {t("config.contact")}
            </TabsTrigger>
          </TabsList>

          <TabsContent value="appearance">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Palette className="h-5 w-5" />
                  Apariencia
                </CardTitle>
                <CardDescription>
                  Personaliza la apariencia de la interfaz
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                {/* Navigation Layout */}
                <div>
                  <Label className="text-base font-medium">Tipo de navegación</Label>
                  <p className="text-sm text-muted-foreground mb-4">
                    Elige entre barra de navegación superior o barra lateral
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <button
                      onClick={() => setNavLayout("top")}
                      className={cn(
                        "border-2 rounded-lg p-4 text-left transition-colors",
                        navLayout === "top"
                          ? "border-primary bg-primary/5"
                          : "border-muted hover:border-muted-foreground/30"
                      )}
                    >
                      <div className="flex items-center gap-3 mb-3">
                        <PanelTop className="h-5 w-5" />
                        <span className="font-medium">Barra superior</span>
                      </div>
                      {/* Preview */}
                      <div className="border rounded bg-muted/50 p-2 space-y-1">
                        <div className="h-3 bg-foreground/20 rounded w-full" />
                        <div className="h-16 bg-background rounded" />
                      </div>
                      <p className="text-xs text-muted-foreground mt-2">
                        Navegación horizontal clásica en la parte superior
                      </p>
                    </button>
                    <button
                      onClick={() => setNavLayout("sidebar")}
                      className={cn(
                        "border-2 rounded-lg p-4 text-left transition-colors",
                        navLayout === "sidebar"
                          ? "border-primary bg-primary/5"
                          : "border-muted hover:border-muted-foreground/30"
                      )}
                    >
                      <div className="flex items-center gap-3 mb-3">
                        <PanelLeft className="h-5 w-5" />
                        <span className="font-medium">Barra lateral</span>
                      </div>
                      {/* Preview */}
                      <div className="border rounded bg-muted/50 p-2 flex gap-1">
                        <div className="w-6 h-[4.5rem] bg-foreground/20 rounded shrink-0" />
                        <div className="flex-1 h-[4.5rem] bg-background rounded" />
                      </div>
                      <p className="text-xs text-muted-foreground mt-2">
                        Navegación vertical colapsable a la izquierda
                      </p>
                    </button>
                  </div>
                </div>

                {/* Theme */}
                <div className="border-t pt-6">
                  <Label className="text-base font-medium">Tema</Label>
                  <p className="text-sm text-muted-foreground mb-4">
                    Elige entre modo claro u oscuro
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <button
                      onClick={() => setTheme("light")}
                      className={cn(
                        "border-2 rounded-lg p-4 text-left transition-colors",
                        theme === "light"
                          ? "border-primary bg-primary/5"
                          : "border-muted hover:border-muted-foreground/30"
                      )}
                    >
                      <div className="flex items-center gap-3 mb-3">
                        <Sun className="h-5 w-5" />
                        <span className="font-medium">Claro</span>
                      </div>
                      <div className="border rounded p-2 bg-white">
                        <div className="h-2 bg-gray-200 rounded w-full mb-1" />
                        <div className="h-2 bg-gray-100 rounded w-3/4 mb-1" />
                        <div className="h-2 bg-gray-200 rounded w-1/2" />
                      </div>
                    </button>
                    <button
                      onClick={() => setTheme("dark")}
                      className={cn(
                        "border-2 rounded-lg p-4 text-left transition-colors",
                        theme === "dark"
                          ? "border-primary bg-primary/5"
                          : "border-muted hover:border-muted-foreground/30"
                      )}
                    >
                      <div className="flex items-center gap-3 mb-3">
                        <Moon className="h-5 w-5" />
                        <span className="font-medium">Oscuro</span>
                      </div>
                      <div className="border rounded p-2 bg-gray-900">
                        <div className="h-2 bg-gray-700 rounded w-full mb-1" />
                        <div className="h-2 bg-gray-800 rounded w-3/4 mb-1" />
                        <div className="h-2 bg-gray-700 rounded w-1/2" />
                      </div>
                    </button>
                  </div>
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="contact">
            <Card>
              <CardHeader>
                <CardTitle>{t("config.contactTitle")}</CardTitle>
                <CardDescription>{t("config.contactDesc")}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="flex items-start gap-4 p-4 rounded-lg border bg-muted/40">
                  <div className="h-12 w-12 rounded-full bg-primary/10 flex items-center justify-center flex-shrink-0">
                    <span className="text-lg font-semibold text-primary">BS</span>
                  </div>
                  <div className="space-y-1">
                    <p className="font-semibold text-base">Brian Schmidt</p>
                    <p className="text-sm text-muted-foreground">{t("config.contactRole")}</p>
                  </div>
                </div>

                <div className="space-y-3">
                  <a
                    href="mailto:brians444@gmail.com"
                    className="flex items-center gap-3 p-3 rounded-lg border hover:bg-muted/50 transition-colors group"
                  >
                    <Mail className="h-5 w-5 text-muted-foreground group-hover:text-primary transition-colors" />
                    <div>
                      <p className="text-xs text-muted-foreground">{t("config.contactEmail")}</p>
                      <p className="text-sm font-medium">brians444@gmail.com</p>
                    </div>
                    <ExternalLink className="h-4 w-4 text-muted-foreground ml-auto opacity-0 group-hover:opacity-100 transition-opacity" />
                  </a>
                </div>

                <p className="text-xs text-muted-foreground pt-2 border-t">
                  {t("config.contactFooter")}
                </p>
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>
      </div>
    </div>
  );
}