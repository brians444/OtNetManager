"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { searchService } from "@/lib/services";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Search, Server, Globe, MapPin, Building, Network, Cable, X } from "lucide-react";
import { SearchResult } from "@/types";
import { useTranslation } from "@/i18n/i18n-provider";

const typeIcons: Record<string, React.ReactNode> = {
  device: <Server className="h-4 w-4" />,
  interface: <Network className="h-4 w-4" />,
  subnet: <Globe className="h-4 w-4" />,
  location: <MapPin className="h-4 w-4" />,
  sector: <Building className="h-4 w-4" />,
  instalacion: <Building className="h-4 w-4" />,
  switch: <Network className="h-4 w-4" />,
  vlan: <Cable className="h-4 w-4" />,
};

const typeLabelKeys: Record<string, string> = {
  device: "search.typeLabels.device",
  interface: "search.typeLabels.interface",
  subnet: "search.typeLabels.subnet",
  location: "search.typeLabels.location",
  sector: "search.typeLabels.sector",
  instalacion: "search.typeLabels.instalacion",
  switch: "search.typeLabels.switch",
  vlan: "search.typeLabels.vlan",
};

const typeColors: Record<string, string> = {
  device: "bg-blue-500",
  interface: "bg-purple-500",
  subnet: "bg-green-500",
  location: "bg-orange-500",
  sector: "bg-yellow-500",
  instalacion: "bg-pink-500",
  switch: "bg-cyan-500",
  vlan: "bg-indigo-500",
};

export function GlobalSearch() {
  const { t } = useTranslation();
  const [isOpen, setIsOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const router = useRouter();

  const { data: searchResults, isLoading } = useQuery({
    queryKey: ["global-search", query],
    queryFn: () => searchService.search(query),
    enabled: isOpen && query.length >= 2,
    staleTime: 30000,
    retry: false,
  });

  // Handle keyboard shortcuts
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // Ctrl+K to open search
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        setIsOpen(true);
        setTimeout(() => inputRef.current?.focus(), 100);
      }

      // Escape to close
      if (e.key === "Escape" && isOpen) {
        setIsOpen(false);
        setQuery("");
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [isOpen]);

  // Handle click outside
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };

    if (isOpen) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [isOpen]);

  // Reset selected index when results change
  useEffect(() => {
    setSelectedIndex(0);
  }, [searchResults]);

  const navigateToResult = useCallback((result: SearchResult) => {
    router.push(result.url);
    setIsOpen(false);
    setQuery("");
  }, [router]);

  const handleKeyNavigation = useCallback(
    (e: React.KeyboardEvent) => {
      const results = searchResults?.results || [];

      if (e.key === "ArrowDown") {
        e.preventDefault();
        setSelectedIndex((prev) => Math.min(prev + 1, results.length - 1));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setSelectedIndex((prev) => Math.max(prev - 1, 0));
      } else if (e.key === "Enter" && results[selectedIndex]) {
        e.preventDefault();
        navigateToResult(results[selectedIndex]);
      }
    },
    [searchResults, selectedIndex, navigateToResult]
  );

  // Group results by type
  const groupedResults = searchResults?.results?.reduce((acc, result) => {
    if (!acc[result.type]) {
      acc[result.type] = [];
    }
    acc[result.type].push(result);
    return acc;
  }, {} as Record<string, SearchResult[]>) || {};

  const flatResults = searchResults?.results || [];

  return (
    <div ref={containerRef} className="relative">
      {/* Search Trigger */}
      <button
        onClick={() => {
          setIsOpen(true);
          setTimeout(() => inputRef.current?.focus(), 100);
        }}
        className="flex items-center gap-2 px-3 py-1.5 text-sm text-muted-foreground border rounded-md hover:bg-muted transition-colors"
      >
        <Search className="h-4 w-4" />
        <span className="hidden sm:inline">{t("search.placeholder")}</span>
        <kbd className="hidden sm:inline-flex h-5 select-none items-center gap-1 rounded border bg-muted px-1.5 font-mono text-[10px] font-medium">
          <span className="text-xs">Ctrl</span>K
        </kbd>
      </button>

      {/* Search Modal */}
      {isOpen && (
        <div className="fixed inset-0 z-50 flex items-start justify-center pt-[20vh] bg-black/50">
          <div className="w-full max-w-xl bg-background border rounded-lg shadow-2xl overflow-hidden">
            {/* Search Input */}
            <div className="flex items-center gap-2 p-3 border-b">
              <Search className="h-5 w-5 text-muted-foreground" />
              <Input
                ref={inputRef}
                type="text"
                placeholder={t("search.inputPlaceholder")}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={handleKeyNavigation}
                className="flex-1 border-0 focus-visible:ring-0 focus-visible:ring-offset-0"
              />
              {query && (
                <button onClick={() => setQuery("")} className="p-1 hover:bg-muted rounded">
                  <X className="h-4 w-4" />
                </button>
              )}
              <button onClick={() => setIsOpen(false)} className="text-xs text-muted-foreground">
                ESC
              </button>
            </div>

            {/* Results */}
            <div className="max-h-[400px] overflow-y-auto">
              {isLoading && query.length >= 2 && (
                <div className="p-4 text-center text-muted-foreground">
                  {t("search.searching")}
                </div>
              )}

              {!isLoading && query.length >= 2 && flatResults.length === 0 && (
                <div className="p-4 text-center text-muted-foreground">
                  {t("search.noResults", { query })}
                </div>
              )}

              {query.length < 2 && (
                <div className="p-4 text-center text-muted-foreground">
                  {t("search.minChars")}
                </div>
              )}

              {!isLoading && flatResults.length > 0 && (
                <div className="py-2">
                  {Object.entries(groupedResults).map(([type, results]) => (
                    <div key={type}>
                      <div className="px-3 py-1.5 text-xs font-semibold text-muted-foreground uppercase tracking-wider bg-muted/50">
                        {typeLabelKeys[type] ? t(typeLabelKeys[type]) : type} ({results.length})
                      </div>
                      {results.map((result, idx) => {
                        const globalIndex = flatResults.findIndex(
                          (r) => r.id === result.id && r.type === result.type
                        );
                        return (
                          <button
                            key={`${result.type}-${result.id}`}
                            onClick={() => navigateToResult(result)}
                            className={`w-full flex items-center gap-3 px-3 py-2 text-left hover:bg-muted transition-colors ${
                              globalIndex === selectedIndex ? "bg-muted" : ""
                            }`}
                          >
                            <div className={`p-1.5 rounded ${typeColors[result.type]} text-white`}>
                              {typeIcons[result.type]}
                            </div>
                            <div className="flex-1 min-w-0">
                              <p className="font-medium truncate">{result.title}</p>
                              <p className="text-sm text-muted-foreground truncate">
                                {result.subtitle}
                              </p>
                            </div>
                            <Badge variant="outline" className="text-xs">
                              {result.match_field}: {result.match_value.substring(0, 20)}
                              {result.match_value.length > 20 ? "..." : ""}
                            </Badge>
                          </button>
                        );
                      })}
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Footer */}
            <div className="flex items-center justify-between px-3 py-2 border-t bg-muted/30 text-xs text-muted-foreground">
              <div className="flex items-center gap-2">
                <kbd className="px-1.5 py-0.5 bg-muted rounded border">↑↓</kbd>
                <span>{t("search.navigate")}</span>
                <kbd className="px-1.5 py-0.5 bg-muted rounded border">Enter</kbd>
                <span>{t("search.selectResult")}</span>
              </div>
              {searchResults && (
                <span>{t("search.results", { count: String(searchResults.total) })}</span>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
