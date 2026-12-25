"use client";

import { useState, useEffect, useCallback } from "react";

export type NavLayout = "top" | "sidebar";

const STORAGE_KEY = "nav_layout";
const DEFAULT_LAYOUT: NavLayout = "top";

// Custom event for cross-component sync
const NAV_LAYOUT_CHANGE_EVENT = "nav-layout-change";

export function useNavLayout() {
  const [layout, setLayoutState] = useState<NavLayout>(DEFAULT_LAYOUT);
  const [isLoaded, setIsLoaded] = useState(false);

  useEffect(() => {
    const stored = localStorage.getItem(STORAGE_KEY) as NavLayout | null;
    if (stored === "top" || stored === "sidebar") {
      setLayoutState(stored);
    }
    setIsLoaded(true);

    const handleChange = (e: Event) => {
      const detail = (e as CustomEvent<NavLayout>).detail;
      setLayoutState(detail);
    };
    window.addEventListener(NAV_LAYOUT_CHANGE_EVENT, handleChange);
    return () => window.removeEventListener(NAV_LAYOUT_CHANGE_EVENT, handleChange);
  }, []);

  const setLayout = useCallback((newLayout: NavLayout) => {
    localStorage.setItem(STORAGE_KEY, newLayout);
    setLayoutState(newLayout);
    window.dispatchEvent(
      new CustomEvent(NAV_LAYOUT_CHANGE_EVENT, { detail: newLayout })
    );
  }, []);

  return { layout, setLayout, isLoaded };
}
