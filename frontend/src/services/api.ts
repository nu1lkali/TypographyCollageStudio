const BASE = "";

async function jget<T = any>(url: string): Promise<T> {
  const r = await fetch(BASE + url);
  if (!r.ok) throw new Error((await r.text()) || `HTTP ${r.status}`);
  return r.json();
}

async function jpost<T = any>(url: string, body: any): Promise<T> {
  const r = await fetch(BASE + url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    let msg = `HTTP ${r.status}`;
    try {
      const j = await r.json();
      msg = j.detail || msg;
    } catch {
      /* ignore */
    }
    throw new Error(msg);
  }
  return r.json();
}

async function jbin(url: string, body: any): Promise<Blob> {
  const r = await fetch(BASE + url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.blob();
}

export const api = {
  health: () => jget("/api/health"),
  meta: () => jget("/api/meta"),

  fonts: (q = "", category = "", cjkOnly = false) =>
    jget(`/api/fonts?q=${encodeURIComponent(q)}&category=${encodeURIComponent(category)}&cjk_only=${cjkOnly}`),
  fontCategories: () => jget("/api/fonts/categories"),
  scanFonts: (force = true) => jpost(`/api/fonts/scan?force=${force}`, {}),
  coverage: (font_id: string, text: string) => jpost("/api/fonts/coverage", { font_id, text }),
  fontPreviewUrl: (id: string, text: string, px = 34) =>
    `${BASE}/api/fonts/${id}/preview?text=${encodeURIComponent(text)}&px=${px}`,
  subsetUrl: (id: string, chars: string) =>
    `${BASE}/api/fonts/${id}/subset?chars=${encodeURIComponent(chars)}`,
  uploadFont: async (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    const r = await fetch(BASE + "/api/fonts/upload", { method: "POST", body: fd });
    if (!r.ok) throw new Error(await r.text());
    return r.json();
  },

  presets: () => jget("/api/presets"),
  generate: (project: any, preset?: string, seed?: number, candidates = 16, respect_locks = true) =>
    jpost("/api/layout/generate", { project, preset, seed, candidates, respect_locks }),
  redesign: (project: any, item_id: string, fields: string[], seed?: number) =>
    jpost("/api/layout/redesign", { project, item_id, fields, seed }),
  geometry: (item: any) => jpost("/api/layout/geometry", { item }),

  svg: (project: any, mode = "text", background = "raster") =>
    jpost("/api/render/svg", { project, mode, background, bg_max: 1100 }),
  previewBlob: (project: any, max_px = 1800, soft_proof = false) =>
    jbin("/api/render/preview", { project, max_px, soft_proof }),
  backgroundBlob: (project: any, max_px = 1100) => jbin("/api/render/background", { project, max_px }),
  profiles: () => jget("/api/export/profiles"),
  softproofBlob: (project: any, max_px = 1200, profile?: string) =>
    jbin("/api/render/softproof", { project, max_px, profile }),

  newProject: (payload: any) => jpost("/api/projects/new", payload),
  saveProject: (project: any, filename?: string) => jpost("/api/projects/save", { project, filename }),
  openProject: (payload: { filename?: string; path?: string }) => jpost("/api/projects/open", payload),
  listProjects: () => jget("/api/projects"),
  autosave: (project: any) => jpost("/api/projects/autosave", { project }),
  getAutosave: () => jget("/api/projects/autosave"),
  history: (id: string) => jget(`/api/projects/${id}/history`),
  loadHistory: (project_id: string, file: string) => jpost("/api/projects/history/load", { project_id, file }),

  preflight: (project: any, options: any) => jpost("/api/export/preflight", { project, options }),
  exportProject: (project: any, options: any) => jpost("/api/export", { project, options }),
  downloadUrl: (filename: string) => `${BASE}/api/export/download/${encodeURIComponent(filename)}`,
};
