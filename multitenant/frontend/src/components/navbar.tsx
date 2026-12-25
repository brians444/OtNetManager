"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Globe, Home, Server, Network, Layers, Users, LogOut, Settings, Upload, MapPin, User, ChevronDown, Shield, ShieldCheck, Radar, RadioTower, KeyRound, Cable, LayoutDashboard, Activity, Bell, Grid3X3, Building2 } from "lucide-react";
import { useEffect, useState } from "react";
import { authService } from "@/lib/services";
import { GlobalSearch } from "@/components/global-search";
import { LanguageSelector } from "@/components/language-selector";
import { TenantSelector } from "@/components/tenant-selector";
import { CurrentUser } from "@/types";
import { useTranslation } from "@/i18n/i18n-provider";

export function Navbar() {
  const pathname = usePathname();
  const { t } = useTranslation();
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [showUserMenu, setShowUserMenu] = useState(false);
  const [currentUser, setCurrentUser] = useState<CurrentUser | null>(null);

  useEffect(() => {
    const token = localStorage.getItem("access_token");
    setIsAuthenticated(!!token);

    if (token) {
      authService.getMe()
        .then(user => setCurrentUser(user))
        .catch(() => setCurrentUser(null));
    }
  }, [pathname]);

  const handleLogout = () => {
    localStorage.removeItem("access_token");
    localStorage.removeItem("refresh_token");
    window.location.href = "/login";
  };

  if (pathname === "/login") {
    return null;
  }

  return (
    <nav className="border-b bg-background">
      <div className="container mx-auto px-4">
        <div className="flex h-16 items-center justify-between">
          <div className="flex items-center gap-6">
            <Link href="/" className="flex items-center gap-2 font-bold text-lg whitespace-nowrap">
              <Home className="h-5 w-5 shrink-0" />
              {t("nav.appName")}
            </Link>
            {isAuthenticated && (
              <div className="flex items-center gap-1">
                <Link href="/dashboard">
                  <Button variant={pathname === "/dashboard" ? "default" : "ghost"} size="sm">
                    <LayoutDashboard className="h-4 w-4 mr-2" />
                    {t("nav.dashboard")}
                  </Button>
                </Link>
                <Link href="/devices">
                  <Button variant={pathname === "/devices" ? "default" : "ghost"} size="sm">
                    <Server className="h-4 w-4 mr-2" />
                    {t("nav.devices")}
                  </Button>
                </Link>
                <Link href="/subnets">
                  <Button variant={pathname === "/subnets" ? "default" : "ghost"} size="sm">
                    <Globe className="h-4 w-4 mr-2" />
                    {t("nav.subnets")}
                  </Button>
                </Link>
                <Link href="/asset-types">
                  <Button variant={pathname === "/asset-types" ? "default" : "ghost"} size="sm">
                    <Layers className="h-4 w-4 mr-2" />
                    {t("nav.types")}
                  </Button>
                </Link>
                <Link href="/network-levels">
                  <Button variant={pathname === "/network-levels" ? "default" : "ghost"} size="sm">
                    <Network className="h-4 w-4 mr-2" />
                    {t("nav.levels")}
                  </Button>
                </Link>
                <Link href="/locations-sectors">
                  <Button variant={pathname === "/locations-sectors" ? "default" : "ghost"} size="sm">
                    <MapPin className="h-4 w-4 mr-2" />
                    {t("nav.locations")}
                  </Button>
                </Link>
                <Link href="/switches-vlans">
                  <Button variant={pathname === "/switches-vlans" ? "default" : "ghost"} size="sm">
                    <Cable className="h-4 w-4 mr-2" />
                    {t("nav.switchesVlans")}
                  </Button>
                </Link>
                <Link href="/ipam">
                  <Button variant={pathname === "/ipam" ? "default" : "ghost"} size="sm">
                    <Grid3X3 className="h-4 w-4 mr-2" />
                    {t("nav.ipam")}
                  </Button>
                </Link>
                <Link href="/monitoring">
                  <Button variant={pathname === "/monitoring" ? "default" : "ghost"} size="sm">
                    <Activity className="h-4 w-4 mr-2" />
                    {t("nav.monitoring")}
                  </Button>
                </Link>
                <Link href="/alerts">
                  <Button variant={pathname === "/alerts" ? "default" : "ghost"} size="sm">
                    <Bell className="h-4 w-4 mr-2" />
                    {t("nav.alerts")}
                  </Button>
                </Link>
                {currentUser?.is_admin && (
                  <Link href="/network-scan">
                    <Button variant={pathname === "/network-scan" ? "default" : "ghost"} size="sm">
                      <Radar className="h-4 w-4 mr-2" />
                      {t("nav.scan")}
                    </Button>
                  </Link>
                )}
                {currentUser?.is_admin && (
                  <Link href="/collectors">
                    <Button variant={pathname === "/collectors" ? "default" : "ghost"} size="sm">
                      <RadioTower className="h-4 w-4 mr-2" />
                      {t("nav.collectors")}
                    </Button>
                  </Link>
                )}
              </div>
            )}
          </div>
          {isAuthenticated && currentUser && (
            <TenantSelector user={currentUser} />
          )}
          {isAuthenticated && (
            <GlobalSearch />
          )}
          {isAuthenticated && (
            <LanguageSelector />
          )}
          {isAuthenticated && currentUser && (
            <div className="relative">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setShowUserMenu(!showUserMenu)}
                className="flex items-center gap-2"
              >
                <User className="h-4 w-4" />
                <span>{currentUser.username}</span>
                {currentUser.is_admin && (
                  <span className="text-xs bg-primary text-primary-foreground px-1.5 py-0.5 rounded">Admin</span>
                )}
                <ChevronDown className="h-4 w-4" />
              </Button>
              {showUserMenu && (
                <div className="absolute right-0 mt-2 w-56 bg-background border rounded-md shadow-lg z-50">
                  <div className="p-3 border-b">
                    <p className="text-sm font-medium">{currentUser.username}</p>
                    <p className="text-xs text-muted-foreground">{currentUser.email}</p>
                    {currentUser.is_admin && (
                      <p className="text-xs text-primary mt-1">{t("common.administrator")}</p>
                    )}
                  </div>
                  <div className="py-1 border-b">
                    <p className="px-4 py-1 text-xs font-semibold text-muted-foreground uppercase tracking-wider">{t("nav.administration")}</p>
                    <Link href="/users" onClick={() => setShowUserMenu(false)} className="w-full text-left px-4 py-2 text-sm hover:bg-muted flex items-center gap-2">
                      <Users className="h-4 w-4" />
                      {t("nav.users")}
                    </Link>
                    <Link href="/import-export" onClick={() => setShowUserMenu(false)} className="w-full text-left px-4 py-2 text-sm hover:bg-muted flex items-center gap-2">
                      <Upload className="h-4 w-4" />
                      {t("nav.importExport")}
                    </Link>
                    <Link href="/configuration" onClick={() => setShowUserMenu(false)} className="w-full text-left px-4 py-2 text-sm hover:bg-muted flex items-center gap-2">
                      <Settings className="h-4 w-4" />
                      {t("nav.configuration")}
                    </Link>
                    {currentUser.is_admin && (
                      <>
                        <Link href="/roles" onClick={() => setShowUserMenu(false)} className="w-full text-left px-4 py-2 text-sm hover:bg-muted flex items-center gap-2">
                          <KeyRound className="h-4 w-4" />
                          {t("nav.roles")}
                        </Link>
                        <Link href="/audit" onClick={() => setShowUserMenu(false)} className="w-full text-left px-4 py-2 text-sm hover:bg-muted flex items-center gap-2">
                          <Shield className="h-4 w-4" />
                          {t("nav.audit")}
                        </Link>
                      </>
                    )}
                    {currentUser.is_platform_admin && (
                      <Link href="/platform" onClick={() => setShowUserMenu(false)} className="w-full text-left px-4 py-2 text-sm hover:bg-muted flex items-center gap-2">
                        <Building2 className="h-4 w-4" />
                        {t("nav.platform")}
                      </Link>
                    )}
                  </div>
                  <Link href="/security" onClick={() => setShowUserMenu(false)} className="w-full text-left px-4 py-2 text-sm hover:bg-muted flex items-center gap-2 border-b">
                    <ShieldCheck className="h-4 w-4" />
                    {t("nav.security")}
                  </Link>
                  <button
                    onClick={handleLogout}
                    className="w-full text-left px-4 py-2 text-sm hover:bg-muted flex items-center gap-2"
                  >
                    <LogOut className="h-4 w-4" />
                    {t("nav.logout")}
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </nav>
  );
}
