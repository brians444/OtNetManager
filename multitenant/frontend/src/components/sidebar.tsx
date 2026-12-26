"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Button } from "@/components/ui/button";
import {
  Globe, Home, Server, Network, Layers, Users, LogOut, Settings, Upload,
  MapPin, User, Shield, ShieldCheck, Radar, KeyRound, Cable, LayoutDashboard, Activity,
  Bell, Building2, ChevronLeft, ChevronRight, Grid3X3, RadioTower,
} from "lucide-react";
import { useEffect, useState } from "react";
import { authService } from "@/lib/services";
import { GlobalSearch } from "@/components/global-search";
import { LanguageSelector } from "@/components/language-selector";
import { TenantSelector } from "@/components/tenant-selector";
import { CurrentUser } from "@/types";
import { useTranslation } from "@/i18n/i18n-provider";
import { cn } from "@/lib/utils";

const SIDEBAR_COLLAPSED_KEY = "sidebar_collapsed";

const navItems = [
  { href: "/dashboard", tKey: "nav.dashboard", icon: LayoutDashboard },
  { href: "/devices", tKey: "nav.devices", icon: Server },
  { href: "/subnets", tKey: "nav.subnets", icon: Globe },
  { href: "/asset-types", tKey: "nav.types", icon: Layers },
  { href: "/network-levels", tKey: "nav.levels", icon: Network },
  { href: "/locations-sectors", tKey: "nav.locations", icon: MapPin },
  { href: "/switches-vlans", tKey: "nav.switchesVlans", icon: Cable },
  { href: "/ipam", tKey: "nav.ipam", icon: Grid3X3 },
  { href: "/monitoring", tKey: "nav.monitoring", icon: Activity },
  { href: "/alerts", tKey: "nav.alerts", icon: Bell },
];

const adminNavItems = [
  { href: "/network-scan", tKey: "nav.scan", icon: Radar },
  { href: "/collectors", tKey: "nav.collectors", icon: RadioTower },
];

const menuItems = [
  { href: "/users", tKey: "nav.users", icon: Users },
  { href: "/import-export", tKey: "nav.importExport", icon: Upload },
  { href: "/configuration", tKey: "nav.configuration", icon: Settings },
];

const adminMenuItems = [
  { href: "/roles", tKey: "nav.roles", icon: KeyRound },
  { href: "/audit", tKey: "nav.audit", icon: Shield },
];

const platformMenuItems = [
  { href: "/platform", tKey: "nav.platform", icon: Building2 },
];

export function Sidebar() {
  const pathname = usePathname();
  const { t } = useTranslation();
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [currentUser, setCurrentUser] = useState<CurrentUser | null>(null);
  const [collapsed, setCollapsed] = useState(false);

  useEffect(() => {
    const stored = localStorage.getItem(SIDEBAR_COLLAPSED_KEY);
    if (stored === "true") setCollapsed(true);
  }, []);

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

  const toggleCollapsed = () => {
    const next = !collapsed;
    setCollapsed(next);
    localStorage.setItem(SIDEBAR_COLLAPSED_KEY, String(next));
  };

  if (pathname === "/login") {
    return null;
  }

  const width = collapsed ? "w-16" : "w-60";

  return (
    <aside className={cn(
      "fixed left-0 top-0 h-screen border-r bg-background flex flex-col z-40 transition-all duration-200",
      width
    )}>
      {/* Logo */}
      <div className="flex items-center h-16 px-3 border-b shrink-0">
        <Link href="/" title={t("nav.appName")} className="flex items-center gap-2 font-bold text-lg overflow-hidden">
          <Home className="h-5 w-5 shrink-0" />
          {!collapsed && <span className="truncate">{t("nav.appShortName")}</span>}
        </Link>
      </div>

      {isAuthenticated && currentUser && !collapsed && (
        <div className="px-3 py-2 border-b shrink-0">
          <TenantSelector user={currentUser} />
        </div>
      )}

      {/* Search */}
      {isAuthenticated && !collapsed && (
        <div className="px-3 py-2 border-b shrink-0">
          <GlobalSearch />
        </div>
      )}

      {/* Navigation */}
      {isAuthenticated && (
        <nav className="flex-1 overflow-y-auto py-2 px-2 space-y-1">
          {navItems.map((item) => {
            const isActive = pathname === item.href;
            const label = t(item.tKey);
            return (
              <Link key={item.href} href={item.href}>
                <Button
                  variant={isActive ? "default" : "ghost"}
                  size="sm"
                  className={cn("w-full justify-start gap-2", collapsed && "justify-center px-0")}
                  title={collapsed ? label : undefined}
                >
                  <item.icon className="h-4 w-4 shrink-0" />
                  {!collapsed && <span>{label}</span>}
                </Button>
              </Link>
            );
          })}

          {currentUser?.is_admin && adminNavItems.map((item) => {
            const isActive = pathname === item.href;
            const label = t(item.tKey);
            return (
              <Link key={item.href} href={item.href}>
                <Button
                  variant={isActive ? "default" : "ghost"}
                  size="sm"
                  className={cn("w-full justify-start gap-2", collapsed && "justify-center px-0")}
                  title={collapsed ? label : undefined}
                >
                  <item.icon className="h-4 w-4 shrink-0" />
                  {!collapsed && <span>{label}</span>}
                </Button>
              </Link>
            );
          })}

          {/* Separator */}
          <div className="my-2 border-t" />
          {!collapsed && (
            <p className="px-2 py-1 text-xs font-semibold text-muted-foreground uppercase tracking-wider">
              {t("nav.administration")}
            </p>
          )}

          {menuItems.map((item) => {
            const isActive = pathname === item.href;
            const label = t(item.tKey);
            return (
              <Link key={item.href} href={item.href}>
                <Button
                  variant={isActive ? "default" : "ghost"}
                  size="sm"
                  className={cn("w-full justify-start gap-2", collapsed && "justify-center px-0")}
                  title={collapsed ? label : undefined}
                >
                  <item.icon className="h-4 w-4 shrink-0" />
                  {!collapsed && <span>{label}</span>}
                </Button>
              </Link>
            );
          })}

          {[
            ...(currentUser?.is_admin ? adminMenuItems : []),
            ...(currentUser?.is_platform_admin ? platformMenuItems : []),
          ].map((item) => {
            const isActive = pathname === item.href;
            const label = t(item.tKey);
            return (
              <Link key={item.href} href={item.href}>
                <Button
                  variant={isActive ? "default" : "ghost"}
                  size="sm"
                  className={cn("w-full justify-start gap-2", collapsed && "justify-center px-0")}
                  title={collapsed ? label : undefined}
                >
                  <item.icon className="h-4 w-4 shrink-0" />
                  {!collapsed && <span>{label}</span>}
                </Button>
              </Link>
            );
          })}
        </nav>
      )}

      {/* Bottom: user info + collapse toggle */}
      <div className="border-t shrink-0">
        {isAuthenticated && currentUser && (
          <div className={cn("px-2 py-2 space-y-1", collapsed && "px-1")}>
            {!collapsed && (
              <div className="px-2 py-1">
                <p className="text-sm font-medium truncate">{currentUser.username}</p>
                <p className="text-xs text-muted-foreground truncate">{currentUser.email}</p>
                {currentUser.is_admin && (
                  <span className="text-xs bg-primary text-primary-foreground px-1.5 py-0.5 rounded">{t("common.admin")}</span>
                )}
              </div>
            )}
            {!collapsed && (
              <div className="px-2 py-1">
                <LanguageSelector />
              </div>
            )}
            <Link href="/security">
              <Button
                variant={pathname === "/security" ? "default" : "ghost"}
                size="sm"
                className={cn("w-full justify-start gap-2", collapsed && "justify-center px-0")}
                title={collapsed ? t("nav.security") : undefined}
              >
                <ShieldCheck className="h-4 w-4 shrink-0" />
                {!collapsed && <span>{t("nav.security")}</span>}
              </Button>
            </Link>
            <Button
              variant="ghost"
              size="sm"
              onClick={handleLogout}
              className={cn("w-full justify-start gap-2", collapsed && "justify-center px-0")}
              title={collapsed ? t("nav.logout") : undefined}
            >
              <LogOut className="h-4 w-4 shrink-0" />
              {!collapsed && <span>{t("nav.logout")}</span>}
            </Button>
          </div>
        )}

        {/* Collapse toggle */}
        <div className="px-2 py-2 border-t">
          <Button
            variant="ghost"
            size="sm"
            onClick={toggleCollapsed}
            className={cn("w-full justify-start gap-2", collapsed && "justify-center px-0")}
            title={collapsed ? t("nav.expand") : t("nav.collapse")}
          >
            {collapsed ? (
              <ChevronRight className="h-4 w-4 shrink-0" />
            ) : (
              <>
                <ChevronLeft className="h-4 w-4 shrink-0" />
                <span>{t("nav.collapse")}</span>
              </>
            )}
          </Button>
        </div>
      </div>
    </aside>
  );
}

export const SIDEBAR_WIDTH = "240px";
export const SIDEBAR_COLLAPSED_WIDTH = "64px";
