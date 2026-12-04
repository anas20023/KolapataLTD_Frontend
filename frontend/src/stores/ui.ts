import { create } from "zustand";

export type ThemeMode = "dark" | "light";

interface UiState {
  theme: ThemeMode;
  mobileNavOpen: boolean;
  setTheme: (theme: ThemeMode) => void;
  toggleTheme: () => void;
  setMobileNavOpen: (open: boolean) => void;
}

export const useUiStore = create<UiState>((set) => ({
  theme: "dark",
  mobileNavOpen: false,
  setTheme: (theme) => set({ theme }),
  toggleTheme: () =>
    set((state) => ({ theme: state.theme === "dark" ? "light" : "dark" })),
  setMobileNavOpen: (mobileNavOpen) => set({ mobileNavOpen }),
}));
