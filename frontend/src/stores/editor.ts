import { defineStore } from "pinia";
import { api } from "../services/api";

const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v));
const uid = (p = "it") => `${p}_${Math.random().toString(36).slice(2, 11)}`;

export const SAMPLE_LINES = [
  "山海之间",
  "旧书店的午后",
  "我们终将重逢",
  "复古电影海报",
  "城市记忆档案",
  "一九九七年的夏天",
  "光的形状",
  "CITY MEMORY",
  "在那个没有空调的夏天",
  "所有关于南方的想象",
  "胶片质感",
  "印刷实验",
  "旧日光影",
  "一个人的电影院",
  "风从海上来",
  "关于时间的一次练习",
  "海报设计研究所",
  "纸上展览",
  "南方潮湿",
  "回声",
  "视觉档案",
  "夜里三点的收音机",
  "慢一点也没关系",
  "第三期",
];

export function blankItem(partial: any = {}) {
  return {
    id: uid(),
    name: "",
    text: "",
    tier: 3,
    font_id: "",
    font_family: "",
    fallback_ids: [],
    size: 120,
    color: {
      mode: "rgb",
      rgb: { r: 233, g: 224, b: 200 },
      cmyk: { c: 0, m: 4, y: 14, k: 9 },
      name: null,
    },
    direction: "h",
    rotation: 0,
    x: 0,
    y: 0,
    w: 0,
    h: 0,
    opacity: 1,
    letter_spacing: 0,
    line_spacing: 1,
    align: "left",
    effects: {
      wear: 0,
      grain: 0,
      ink_loss: 0,
      shadow: 0,
      shadow_offset: 0.05,
      stroke: 0,
      misregistration: 0,
      opacity: 1,
    },
    locked: false,
    lock_flags: {
      position: false,
      font: false,
      color: false,
      size: false,
      rotation: false,
      direction: false,
      effects: false,
    },
    hidden: false,
    auto: false,
    z: 1,
    meta: {},
    ...partial,
  };
}

let svgTimer: any = null;
let autosaveTimer: any = null;

export const useEditor = defineStore("editor", {
  state: () => ({
    project: null as any,
    selection: [] as string[],
    svg: "",
    zoom: 0.16,
    pan: { x: 0, y: 0 },
    viewport: { w: 1000, h: 700 },
    needFit: true,
    showGrid: false,
    showSafe: true,
    showBleed: true,
    showGuides: true,
    snap: true,
    busy: "" as string,
    toast: "" as string,
    toastTone: "info" as "info" | "warn" | "error" | "ok",
    snapshots: [] as string[],
    snapIdx: -1,
    fontList: [] as any[],
    fontCats: [] as any[],
    presets: [] as any[],
    profiles: [] as any[],
    leftTab: "text" as "text" | "fonts" | "layout" | "effects",
    rightTab: "props" as "props" | "layers" | "history",
    candidates: 16,
    autoGenerate: true,
    respectLocks: true,
    projectFiles: [] as any[],
    historyFiles: [] as any[],
    lastExport: null as any,
    svgMode: "text" as "text" | "outline",
    softProof: false,
    ready: false,
    editId: "" as string,
    fontQuery: "",
    fontCat: "",
    fontCjkOnly: true,
    textQuery: "",
    genMs: 0,
    score: 0,
    warnings: [] as string[],
  }),

  getters: {
    canvasPx(state) {
      const c = state.project?.canvas;
      if (!c) return { w: 1000, h: 400 };
      const k = 25.4;
      return {
        w: Math.max(1, Math.round((c.width_mm / k) * c.dpi)),
        h: Math.max(1, Math.round((c.height_mm / k) * c.dpi)),
      };
    },
    selected(state): any[] {
      const items = state.project?.items || [];
      return items.filter((i: any) => state.selection.includes(i.id));
    },
    primary(): any | null {
      return this.selected.length ? this.selected[0] : null;
    },
    canUndo(state) {
      return state.snapIdx > 0;
    },
    canRedo(state) {
      return state.snapIdx < state.snapshots.length - 1;
    },
    visibleItems(state): any[] {
      return (state.project?.items || []).filter((i: any) => !i.hidden);
    },
    cjkFonts(state): any[] {
      return state.fontList.filter((f: any) => f.is_cjk);
    },
  },

  actions: {
    notify(text: string, tone: "info" | "warn" | "error" | "ok" = "info") {
      this.toast = text;
      this.toastTone = tone;
      setTimeout(() => {
        if (this.toast === text) this.toast = "";
      }, 3800);
    },

    async init() {
      const [meta, presets, cats] = await Promise.all([api.meta(), api.presets(), api.fontCategories()]);
      this.presets = presets;
      this.fontCats = cats;
      try {
        this.profiles = await api.profiles();
      } catch {
        this.profiles = [];
      }
      let project: any = null;
      try {
        project = await api.getAutosave();
      } catch {
        project = null;
      }
      if (!project) project = await api.newProject({ name: "未命名项目", width_mm: 1000, height_mm: 400, dpi: 150 });
      this.setProject(project, true);
      await this.loadFonts();
      this.ready = true;
      this.refreshSvg();
    },

    setProject(project: any, resetHistory = false) {
      this.project = project;
      this.selection = [];
      if (resetHistory) {
        this.snapshots = [JSON.stringify(project)];
        this.snapIdx = 0;
      }
      this.needFit = true;
    },

    async loadFonts() {
      const res: any = await api.fonts(this.fontQuery, this.fontCat, this.fontCjkOnly);
      this.fontList = res.items || [];
    },

    defaultFontId(): string {
      const cjk = this.fontList.filter((f: any) => f.is_cjk);
      const pick =
        cjk.find((f: any) => /simsun|宋/i.test(f.family + f.family_local)) ||
        cjk.find((f: any) => /simhei|黑/i.test(f.family + f.family_local)) ||
        cjk[0];
      return pick ? pick.id : "";
    },

    // ---------- 历史 ----------
    commit(label = "") {
      if (!this.project) return;
      const snap = JSON.stringify(this.project);
      if (this.snapshots[this.snapIdx] === snap) return;
      this.snapshots = this.snapshots.slice(0, this.snapIdx + 1);
      this.snapshots.push(snap);
      if (this.snapshots.length > 80) this.snapshots.shift();
      this.snapIdx = this.snapshots.length - 1;
      this.queueAutosave();
      if (label) this.warnings = [];
    },

    undo() {
      if (this.snapIdx <= 0) return;
      this.snapIdx -= 1;
      this.project = JSON.parse(this.snapshots[this.snapIdx]);
      this.selection = this.selection.filter((id) => this.project.items.some((i: any) => i.id === id));
      this.refreshSvg();
    },

    redo() {
      if (this.snapIdx >= this.snapshots.length - 1) return;
      this.snapIdx += 1;
      this.project = JSON.parse(this.snapshots[this.snapIdx]);
      this.selection = this.selection.filter((id) => this.project.items.some((i: any) => i.id === id));
      this.refreshSvg();
    },

    queueAutosave() {
      clearTimeout(autosaveTimer);
      autosaveTimer = setTimeout(() => {
        if (this.project) api.autosave(this.project).catch(() => void 0);
      }, 1500);
    },

    // ---------- 渲染 ----------
    refreshSvg(immediate = false) {
      clearTimeout(svgTimer);
      const run = async () => {
        if (!this.project) return;
        this.busy = "渲染中";
        try {
          const res: any = await api.svg(this.project, this.svgMode, "raster");
          this.svg = res.svg;
          this.applySizes(res.sizes || {});
          this.injectFonts(res.fonts || {});
        } catch (e: any) {
          this.notify(`渲染失败：${e.message}`, "error");
        } finally {
          this.busy = "";
        }
      };
      if (immediate) void run();
      else svgTimer = setTimeout(run, 110);
    },

    applySizes(sizes: Record<string, number[]>) {
      if (!this.project) return;
      for (const item of this.project.items) {
        const s = sizes[item.id];
        if (s) {
          item.w = s[0];
          item.h = s[1];
        }
      }
    },

    injectFonts(map: Record<string, string>) {
      let style = document.getElementById("tcs-fonts") as HTMLStyleElement | null;
      if (!style) {
        style = document.createElement("style");
        style.id = "tcs-fonts";
        document.head.appendChild(style);
      }
      const rules = Object.entries(map)
        .filter(([id]) => !!id)
        .map(
          ([id, chars]) =>
            `@font-face{font-family:"tcs_${id}";src:url("${api.subsetUrl(id, chars)}") format("truetype");font-display:block;}`
        )
        .join("\n");
      if (style.textContent !== rules) style.textContent = rules;
    },

    // ---------- 文字 ----------
    addLines(raw: string, tier = 3) {
      const lines = raw
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter((s) => s.length > 0);
      if (!lines.length) return;
      const fid = this.defaultFontId();
      const font = this.fontList.find((f: any) => f.id === fid);
      const baseZ = (this.project.items as any[]).reduce((m, i) => Math.max(m, i.z), 0);
      const px = this.canvasPx;
      lines.forEach((text, idx) => {
        this.project.items.push(
          blankItem({
            text,
            tier,
            font_id: fid,
            font_family: font ? font.display_name : "",
            size: Math.round(px.h * (tier === 1 ? 0.12 : tier === 2 ? 0.05 : 0.025)),
            x: Math.round(px.w * 0.08),
            y: Math.round(px.h * (0.1 + idx * 0.04)),
            z: baseZ + idx + 1,
            auto: true,
          })
        );
      });
      this.commit(`添加 ${lines.length} 条文字`);
      this.refreshSvg();
    },

    async addItemAt(text = "新文字", cx?: number, cy?: number) {
      const fid = this.defaultFontId();
      const font = this.fontList.find((f: any) => f.id === fid);
      const px = this.canvasPx;
      const item = blankItem({
        text,
        font_id: fid,
        font_family: font ? font.display_name : "",
        size: Math.round(px.h * 0.05),
        z: this.project.items.length + 1,
      });
      try {
        const g: any = await api.geometry(item);
        item.w = g.width;
        item.h = g.height;
      } catch {
        item.w = item.size * text.length;
        item.h = item.size;
      }
      item.x = Math.round(cx ?? px.w / 2 - item.w / 2);
      item.y = Math.round(cy ?? px.h / 2 - item.h / 2);
      this.project.items.push(item);
      this.selection = [item.id];
      this.commit("新增文字");
      this.refreshSvg();
    },

    itemById(id: string) {
      return (this.project?.items || []).find((i: any) => i.id === id);
    },

    patchItem(id: string, patch: any, refresh = true) {
      const item = this.itemById(id);
      if (!item) return;
      Object.assign(item, patch);
      if (refresh) this.refreshSvg();
    },

    patchSelected(patch: any, refresh = true) {
      for (const item of this.selected) Object.assign(item, patch);
      if (refresh) this.refreshSvg();
    },

    deleteSelected() {
      if (!this.selection.length) return;
      const ids = new Set(this.selection);
      this.project.items = this.project.items.filter((i: any) => !ids.has(i.id));
      this.selection = [];
      this.commit("删除");
      this.refreshSvg();
    },

    /** 清空画布：只清文字对象，画布尺寸、预设和背景保持不动，且可以撤销。 */
    clearCanvas() {
      if (!this.project) return;
      const n = this.project.items.length;
      if (!n) {
        this.notify("画布已经是空的", "warn");
        return;
      }
      this.project.items = [];
      this.selection = [];
      this.warnings = [];
      this.commit("清空画布");
      this.refreshSvg(true);
      this.notify(`已清空 ${n} 条文字 · Ctrl+Z 可撤销`, "ok");
    },

    duplicateSelected() {
      if (!this.selection.length) return;
      const maxZ = this.project.items.reduce((m: number, i: any) => Math.max(m, i.z), 0);
      const copies: any[] = [];
      this.selected.forEach((item: any, idx: number) => {
        const c = clone(item);
        c.id = uid();
        c.z = maxZ + idx + 1;
        c.x = item.x + item.size * 0.15;
        c.y = item.y + item.size * 0.15;
        copies.push(c);
        this.project.items.push(c);
      });
      this.selection = copies.map((c) => c.id);
      this.commit("复制对象");
      this.refreshSvg();
    },

    reorderSelected(mode: "front" | "back" | "up" | "down") {
      const list = [...this.project.items].sort((a: any, b: any) => a.z - b.z);
      const sel = new Set(this.selection);
      const picked = list.filter((i: any) => sel.has(i.id));
      const rest = list.filter((i: any) => !sel.has(i.id));
      if (!picked.length) return;
      if (mode === "front") {
        this.project.items = [...rest, ...picked];
      } else if (mode === "back") {
        this.project.items = [...picked, ...rest];
      } else {
        const step = mode === "up" ? 1 : -1;
        for (const item of picked) {
          const idx = list.findIndex((i: any) => i.id === item.id);
          const target = idx + step;
          if (target >= 0 && target < list.length) {
            const other = list[target];
            if (!sel.has(other.id)) {
              const tz = other.z;
              other.z = item.z;
              item.z = tz;
            }
          }
        }
        return this.normalizeZ();
      }
      this.normalizeZ();
    },

    normalizeZ() {
      this.project.items
        .sort((a: any, b: any) => a.z - b.z)
        .forEach((it: any, i: number) => (it.z = i + 1));
      this.commit("调整层级");
      this.refreshSvg();
    },

    // ---------- 排版 ----------
    /** 重新生成要换种子：同一 (文字, 预设, 种子) 结果恒定，种子不变就等于原地不动。 */
    freshSeed(): number {
      const cur = Number(this.project?.seed) || 1;
      return ((cur * 1103515245 + 12345) % 999983) || 1;
    },

    async generate(seed?: number) {
      if (!this.project) return;
      if (!this.project.items.length) {
        this.notify("先录入一些文字再生成", "warn");
        return;
      }
      if (seed === undefined && this.respectLocks && this.project.items.every((i: any) => i.locked)) {
        this.notify("全部对象都已锁定，先解锁再生成", "warn");
        return;
      }
      const useSeed = seed ?? this.freshSeed();
      this.busy = "排版中";
      const t0 = performance.now();
      try {
        // 传后端前把 w/h 清掉不准的部分没关系，后端会按文字重算
        const res: any = await api.generate(
          this.project,
          this.project.preset,
          useSeed,
          this.candidates,
          this.respectLocks
        );
        this.genMs = Math.round(performance.now() - t0);
        this.project = res.project;
        this.score = res.score;
        this.selection = this.selection.filter((id) => this.project.items.some((i: any) => i.id === id));
        const msgs: string[] = [];
        if (res.unplaced?.length) msgs.push(`${res.unplaced.length} 条文字未能放置`);
        if (res.missing?.length) msgs.push(`${res.missing.length} 条文字存在缺字`);
        this.warnings = msgs;
        this.commit("重新生成");
        this.refreshSvg(true);
        this.notify(`生成完成 · 评分 ${res.score} · ${this.genMs}ms`, "ok");
      } catch (e: any) {
        this.notify(`排版失败：${e.message}`, "error");
      } finally {
        this.busy = "";
      }
    },

    async redesign(fields: string[]) {
      if (!this.selection.length) {
        this.notify("先选中一个文字对象", "warn");
        return;
      }
      this.busy = "局部重设";
      try {
        for (const id of this.selection) {
          const res: any = await api.redesign(this.project, id, fields);
          const target = this.itemById(id);
          if (target && res.item) Object.assign(target, res.item);
        }
        this.commit("局部重设");
        this.refreshSvg(true);
      } catch (e: any) {
        this.notify(`局部重设失败：${e.message}`, "error");
      } finally {
        this.busy = "";
      }
    },

    // ---------- 项目 ----------
    async newProject(payload: any) {
      const prj = await api.newProject(payload);
      this.setProject(prj, true);
      this.refreshSvg(true);
      this.notify("已新建项目", "ok");
    },

    async saveProject(filename?: string) {
      try {
        const res: any = await api.saveProject(this.project, filename);
        this.notify(`已保存：${res.filename}`, "ok");
        this.projectFiles = await api.listProjects();
        this.refreshHistory();
      } catch (e: any) {
        this.notify(`保存失败：${e.message}`, "error");
      }
    },

    async openProject(filename: string) {
      try {
        const res: any = await api.openProject({ filename });
        this.setProject(res.project, true);
        this.refreshSvg(true);
        if (res.warnings?.length) this.notify(res.warnings.join("；"), "warn");
        this.refreshHistory();
      } catch (e: any) {
        this.notify(`打开失败：${e.message}`, "error");
      }
    },

    async loadFileList() {
      this.projectFiles = await api.listProjects();
    },

    async refreshHistory() {
      if (!this.project) return;
      try {
        this.historyFiles = await api.history(this.project.id);
      } catch {
        this.historyFiles = [];
      }
    },

    async restoreHistory(file: string) {
      try {
        const prj = await api.loadHistory(this.project.id, file);
        this.setProject(prj, true);
        this.refreshSvg(true);
        this.notify("已恢复历史方案", "ok");
      } catch (e: any) {
        this.notify(`恢复失败：${e.message}`, "error");
      }
    },
  },
});
