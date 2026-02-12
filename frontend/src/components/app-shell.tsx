"use client";

import { useNavLayout } from "@/lib/use-nav-layout";
import { useTheme } from "@/lib/use-theme";
import { Navbar } from "@/components/navbar";
import { Sidebar, SIDEBAR_WIDTH, SIDEBAR_COLLAPSED_WIDTH } from "@/components/sidebar";
import { useEffect, useState } from "react";

const SIDEBAR_COLLAPSED_KEY = "sidebar_collapsed";

export function AppShell({ children }: { children: React.ReactNode }) {
  const { layout, isLoaded } = useNavLayout();
  useTheme(); // Initialize theme on app load
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);

  useEffect(() => {
    if (layout !== "sidebar") return;

    const updateCollapsed = () => {
      setSidebarCollapsed(localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === "true");
    };
    updateCollapsed();

    // Listen for storage changes from the sidebar toggle
    const observer = new MutationObserver(updateCollapsed);
    const interval = setInterval(updateCollapsed, 300);
    return () => {
      observer.disconnect();
      clearInterval(interval);
    };
  }, [layout]);

  if (!isLoaded) {
    return <>{children}</>;
  }

  if (layout === "sidebar") {
    const ml = sidebarCollapsed ? SIDEBAR_COLLAPSED_WIDTH : SIDEBAR_WIDTH;
    return (
      <>
        <Sidebar />
        <div style={{ marginLeft: ml }} className="transition-all duration-200">
          {children}
        </div>
      </>
    );
  }

  return (
    <>
      <Navbar />
      {children}
    </>
  );
}
