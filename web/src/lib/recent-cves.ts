// Son aranan CVE'ler: yalnızca bu tarayıcıya ait bir kolaylık, localStorage'da tutulur.
// skipHydration: sunucu render'ı ile ilk tarayıcı render'ı aynı (boş) kalsın, hydration
// uyuşmazlığı olmasın; depo bileşen bağlandıktan sonra `rehydrate()` ile doldurulur.
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

const MAX_RECENT = 8;

type RecentCves = {
  ids: string[];
  add: (cveId: string) => void;
  clear: () => void;
};

export const useRecentCves = create<RecentCves>()(
  persist(
    (set) => ({
      ids: [],
      add: (cveId) =>
        set((state) => ({
          ids: [cveId, ...state.ids.filter((id) => id !== cveId)].slice(0, MAX_RECENT),
        })),
      clear: () => set({ ids: [] }),
    }),
    {
      name: "advcrawler.recent-cves",
      // window.localStorage: sunucuda ReferenceError → zustand depolamayı atlar. Çıplak
      // `localStorage` Node 26'nın deneysel global'ine düşer ve uyarı basar.
      storage: createJSONStorage(() => window.localStorage),
      partialize: (state) => ({ ids: state.ids }),
      skipHydration: true,
    },
  ),
);
