"use client";

import { useTranslation } from "@/i18n/i18n-provider";
import { Button } from "@/components/ui/button";
import { Globe } from "lucide-react";
import { useState } from "react";

export function LanguageSelector() {
  const { locale, setLocale, t } = useTranslation();
  const [open, setOpen] = useState(false);

  return (
    <div className="relative">
      <Button
        variant="ghost"
        size="sm"
        onClick={() => setOpen(!open)}
        className="flex items-center gap-1"
      >
        <Globe className="h-4 w-4" />
        <span className="text-xs uppercase">{locale}</span>
      </Button>
      {open && (
        <div className="absolute right-0 mt-1 w-36 bg-background border rounded-md shadow-lg z-50">
          <button
            className={`w-full text-left px-3 py-2 text-sm hover:bg-muted flex items-center gap-2 ${locale === "es" ? "font-bold" : ""}`}
            onClick={() => { setLocale("es"); setOpen(false); }}
          >
            {t("language.es")}
          </button>
          <button
            className={`w-full text-left px-3 py-2 text-sm hover:bg-muted flex items-center gap-2 ${locale === "en" ? "font-bold" : ""}`}
            onClick={() => { setLocale("en"); setOpen(false); }}
          >
            {t("language.en")}
          </button>
        </div>
      )}
    </div>
  );
}
