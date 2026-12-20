import { createContext, useEffect, useLayoutEffect, useState } from 'react';

type ColorMode = 'light' | 'dark';

const storageKey = 'browser-script-studio.theme';
const systemTheme = window.matchMedia('(prefers-color-scheme: dark)');

function savedMode(): ColorMode | null {
  try {
    const value = localStorage.getItem(storageKey);
    if (value === 'dark' || value === 'light') return value;
  } catch {
    // Storage may be unavailable in a private or embedded session.
  }
  return null;
}

export function currentMode() {
  return savedMode() ?? (systemTheme.matches ? 'dark' : 'light');
}

export function useColorMode() {
  const [preference, setPreference] = useState(savedMode);
  const [systemDark, setSystemDark] = useState(systemTheme.matches);
  const mode = preference ?? (systemDark ? 'dark' : 'light');

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = mode;
  }, [mode]);

  useEffect(() => {
    const syncSystem = () => setSystemDark(systemTheme.matches);
    const syncPreference = (event: StorageEvent) => {
      if (event.key === storageKey || event.key === null) setPreference(savedMode());
    };
    systemTheme.addEventListener('change', syncSystem);
    window.addEventListener('storage', syncPreference);
    return () => {
      systemTheme.removeEventListener('change', syncSystem);
      window.removeEventListener('storage', syncPreference);
    };
  }, []);

  function toggleMode() {
    const next = mode === 'dark' ? 'light' : 'dark';
    setPreference(next);
    try {
      localStorage.setItem(storageKey, next);
    } catch {
      // Keep the selection for the current page.
    }
  }

  return { mode, toggleMode };
}

export const ColorModeContext = createContext<ReturnType<typeof useColorMode>>({
  mode: 'light',
  toggleMode: () => {},
});
