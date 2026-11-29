<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useEditor } from "../stores/editor";

const ed = useEditor();
const stageEl = ref<HTMLDivElement | null>(null);
const paperEl = ref<HTMLDivElement | null>(null);
const hostEl = ref<HTMLDivElement | null>(null);

const px = computed(() => ed.canvasPx);
const scale = computed(() => ed.zoom || 0.1);

type Mode = "idle" | "drag" | "pan" | "rotate" | "scale" | "marquee";
const mode = ref<Mode>("idle");
const marquee = ref<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
const editing = ref<{ id: string; text: string } | null>(null);
const guideX = ref<number | null>(null);
const guideY = ref<number | null>(null);

let start = { x: 0, y: 0 };
let origin: { id: string; x: number; y: number; w: number; h: number; size: number; rotation: number }[] = [];
let spaceDown = false;
let dragFromItem = "";

function toCanvas(e: PointerEvent | MouseEvent) {
  const r = paperEl.value!.getBoundingClientRect();
  return { x: (e.clientX - r.left) / ed.zoom, y: (e.clientY - r.top) / ed.zoom };
}

function fit() {
  const el = stageEl.value;
  if (!el) return;
  const vw = el.clientWidth - 60;
  const vh = el.clientHeight - 60;
  const z = Math.min(vw / px.value.w, vh / px.value.h);
  ed.zoom = Math.max(0.02, Math.min(2, z));
  ed.pan.x = (el.clientWidth - px.value.w * ed.zoom) / 2;
  ed.pan.y = (el.clientHeight - px.value.h * ed.zoom) / 2;
  ed.needFit = false;
}

function setZoom(z: number, cx?: number, cy?: number) {
  const el = stageEl.value!;
  const rect = el.getBoundingClientRect();
  const ax = cx ?? rect.width / 2;
  const ay = cy ?? rect.height / 2;
  const before = { x: (ax - ed.pan.x) / ed.zoom, y: (ay - ed.pan.y) / ed.zoom };
  ed.zoom = Math.max(0.02, Math.min(3, z));
  ed.pan.x = ax - before.x * ed.zoom;
  ed.pan.y = ay - before.y * ed.zoom;
}

function onWheel(e: WheelEvent) {
  const rect = stageEl.value!.getBoundingClientRect();
  const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
  setZoom(ed.zoom * factor, e.clientX - rect.left, e.clientY - rect.top);
}

function selectOnly(id: string) {
  ed.selection = [id];
}

function toggleSelect(id: string) {
  const i = ed.selection.indexOf(id);
  if (i >= 0) ed.selection.splice(i, 1);
  else ed.selection.push(id);
}

function onDown(e: PointerEvent) {
  if (e.button === 1 || spaceDown || e.altKey) {
    mode.value = "pan";
    start = { x: e.clientX - ed.pan.x, y: e.clientY - ed.pan.y };
    window.addEventListener("pointermove", onPanMove);
    window.addEventListener("pointerup", onUp);
    return;
  }
  const target = e.target as HTMLElement;
  const handle = target.getAttribute?.("data-handle");
  if (handle) {
    beginHandle(handle, e);
    return;
  }
  const host = hostEl.value;
  const itemEl = host?.querySelector(`.tcs-item`) ? (e.target as Element).closest?.(".tcs-item") : null;
  if (itemEl) {
    const id = itemEl.getAttribute("data-id") || "";
    if (e.shiftKey) toggleSelect(id);
    else if (!ed.selection.includes(id)) selectOnly(id);
    dragFromItem = id;
    mode.value = "drag";
    const p = toCanvas(e);
    start = p;
    origin = ed.selected.map((i: any) => ({ id: i.id, x: i.x, y: i.y, w: i.w, h: i.h, size: i.size, rotation: i.rotation }));
    window.addEventListener("pointermove", onDragMove);
    window.addEventListener("pointerup", onUp);
    return;
  }
  // 空白处：框选
  const p = toCanvas(e);
  if (!e.shiftKey) ed.selection = [];
  mode.value = "marquee";
  marquee.value = { x0: p.x, y0: p.y, x1: p.x, y1: p.y };
  window.addEventListener("pointermove", onMarqueeMove);
  window.addEventListener("pointerup", onUp);
}

function beginHandle(handle: string, e: PointerEvent) {
  if (!ed.primary) return;
  mode.value = handle === "rot" ? "rotate" : "scale";
  const p = toCanvas(e);
  start = p;
  origin = ed.selected.map((i: any) => ({ id: i.id, x: i.x, y: i.y, w: i.w, h: i.h, size: i.size, rotation: i.rotation }));
  window.addEventListener("pointermove", handle === "rot" ? onRotateMove : onScaleMove);
  window.addEventListener("pointerup", onUp);
}

function applyDom(item: any) {
  const g = hostEl.value?.querySelector(`.tcs-item[data-id="${item.id}"]`);
  if (g) {
    g.setAttribute(
      "transform",
      `translate(${item.x} ${item.y}) rotate(${item.rotation} ${item.w / 2} ${item.h / 2})`
    );
  }
}

function snapVal(v: number) {
  if (!ed.snap) return v;
  const step = 5;
  return Math.round(v / step) * step;
}

function onDragMove(e: PointerEvent) {
  const p = toCanvas(e);
  let dx = p.x - start.x;
  let dy = p.y - start.y;
  if (e.shiftKey) {
    if (Math.abs(dx) > Math.abs(dy)) dy = 0;
    else dx = 0;
  }
  for (let i = 0; i < origin.length; i++) {
    const o = origin[i];
    const item = ed.itemById(o.id);
    if (!item || item.locked) continue;
    let nx = o.x + dx;
    let ny = o.y + dy;
    if (ed.snap) {
      const candX = Math.round(nx / 5) * 5;
      const candY = Math.round(ny / 5) * 5;
      const cw = px.value.w,
        chh = px.value.h;
      const targets = [0, cw / 2 - o.w / 2, cw - o.w];
      const targetsY = [0, chh / 2 - o.h / 2, chh - o.h];
      const near = (v: number, list: number[]) => list.find((t) => Math.abs(t - v) < 6);
      guideX.value = null;
      guideY.value = null;
      const tx = near(candX, targets);
      const ty = near(candY, targetsY);
      if (tx !== undefined) {
        nx = tx;
        guideX.value = tx + o.w / 2;
      } else nx = candX;
      if (ty !== undefined) {
        ny = ty;
        guideY.value = ty + o.h / 2;
      } else ny = candY;
    }
    item.x = Math.round(nx);
    item.y = Math.round(ny);
    applyDom(item);
  }
}

function onRotateMove(e: PointerEvent) {
  const p = toCanvas(e);
  for (const o of origin) {
    const item = ed.itemById(o.id);
    if (!item || item.locked) continue;
    const cx = o.x + o.w / 2;
    const cy = o.y + o.h / 2;
    let deg = (Math.atan2(p.y - cy, p.x - cx) * 180) / Math.PI + 90;
    if (e.shiftKey) deg = Math.round(deg / 15) * 15;
    else deg = Math.round(deg * 10) / 10;
    item.rotation = Math.round(((deg + 180) % 360) - 180) * 1;
    applyDom(item);
  }
}

function onScaleMove(e: PointerEvent) {
  const p = toCanvas(e);
  const p0 = ed.primary;
  if (!p0) return;
  const o = origin.find((x) => x.id === p0.id);
  if (!o) return;
  const cx = o.x + o.w / 2;
  const cy = o.y + o.h / 2;
  const d0 = Math.hypot(start.x - cx, start.y - cy);
  const d1 = Math.hypot(p.x - cx, p.y - cy);
  if (d0 < 4) return;
  const k = Math.max(0.05, d1 / d0);
  for (const item of ed.selected) {
    if (item.locked) continue;
    const base = origin.find((x) => x.id === item.id);
    if (!base) continue;
    item.size = Math.max(6, Math.round(base.size * k * 10) / 10);
  }
  ed.refreshSvg();
}

function onMarqueeMove(e: PointerEvent) {
  if (!marquee.value) return;
  const p = toCanvas(e);
  marquee.value.x1 = p.x;
  marquee.value.y1 = p.y;
}

function onPanMove(e: PointerEvent) {
  ed.pan.x = e.clientX - start.x;
  ed.pan.y = e.clientY - start.y;
}

function onUp() {
  window.removeEventListener("pointermove", onDragMove);
  window.removeEventListener("pointermove", onRotateMove);
  window.removeEventListener("pointermove", onScaleMove);
  window.removeEventListener("pointermove", onMarqueeMove);
  window.removeEventListener("pointermove", onPanMove);
  window.removeEventListener("pointerup", onUp);
  if (mode.value === "marquee" && marquee.value) {
    const m = marquee.value;
    const x0 = Math.min(m.x0, m.x1),
      x1 = Math.max(m.x0, m.x1),
      y0 = Math.min(m.y0, m.y1),
      y1 = Math.max(m.y0, m.y1);
    if (Math.abs(x1 - x0) > 4 || Math.abs(y1 - y0) > 4) {
      const hit = ed.project.items
        .filter((i: any) => !i.hidden && i.text)
        .filter((i: any) => !(i.x > x1 || i.x + i.w < x0 || i.y > y1 || i.y + i.h < y0))
        .map((i: any) => i.id);
      ed.selection = hit;
    }
  }
  if (mode.value === "drag" && origin.length) ed.commit("移动对象");
  if (mode.value === "rotate") ed.commit("旋转对象");
  if (mode.value === "scale") ed.commit("缩放对象");
  mode.value = "idle";
  marquee.value = null;
  guideX.value = null;
  guideY.value = null;
  dragFromItem = "";
}

function onDbl(e: MouseEvent) {
  const itemEl = (e.target as Element).closest?.(".tcs-item");
  if (!itemEl) {
    const p = toCanvas(e as any);
    ed.addItemAt("新文字", p.x, p.y);
    return;
  }
  const id = itemEl.getAttribute("data-id") || "";
  const item = ed.itemById(id);
  if (!item) return;
  ed.selection = [id];
  editing.value = { id, text: item.text };
  setTimeout(() => {
    const el = document.querySelector(".inline-edit") as HTMLTextAreaElement | null;
    el?.focus();
    el?.select();
  }, 20);
}

function commitEdit() {
  const e = editing.value;
  if (!e) return;
  const item = ed.itemById(e.id);
  if (item && item.text !== e.text) {
    item.text = e.text;
    ed.commit("修改文字");
    ed.refreshSvg();
  }
  editing.value = null;
}

function cancelEdit() {
  editing.value = null;
}

const editStyle = computed(() => {
  const e = editing.value;
  if (!e) return {};
  const item = ed.itemById(e.id);
  if (!item) return {};
  return {
    left: `${item.x * ed.zoom + ed.pan.x}px`,
    top: `${item.y * ed.zoom + ed.pan.y}px`,
    width: `${Math.max(90, item.w * ed.zoom)}px`,
    height: `${Math.max(26, item.h * ed.zoom)}px`,
    fontSize: `${Math.max(11, item.size * ed.zoom)}px`,
  };
});

const primary = computed(() => ed.primary);
const selBoxes = computed(() => ed.selected);
const hs = computed(() => 9 / ed.zoom);
const rotOff = computed(() => 26 / ed.zoom);

const gridLines = computed(() => {
  const out: { x1: number; y1: number; x2: number; y2: number }[] = [];
  const step = px.value.w / 12;
  for (let i = 1; i < 12; i++) out.push({ x1: i * step, y1: 0, x2: i * step, y2: px.value.h });
  const stepy = px.value.h / 6;
  for (let i = 1; i < 6; i++) out.push({ x1: 0, y1: i * stepy, x2: px.value.w, y2: i * stepy });
  return out;
});

const safeRect = computed(() => {
  const c = ed.project.canvas;
  const k = 25.4;
  const s = (c.safe_mm / k) * c.dpi;
  return { x: s, y: s, w: px.value.w - s * 2, h: px.value.h - s * 2 };
});

function keyHandler(e: KeyboardEvent) {
  if (e.code === "Space" && !(e.target as HTMLElement)?.matches?.("input,textarea")) {
    spaceDown = true;
    e.preventDefault();
  }
}
function keyUp(e: KeyboardEvent) {
  if (e.code === "Space") spaceDown = false;
}

let ro: ResizeObserver | null = null;
onMounted(() => {
  fit();
  window.addEventListener("keydown", keyHandler);
  window.addEventListener("keyup", keyUp);
  ro = new ResizeObserver(() => {
    if (ed.needFit) fit();
  });
  if (stageEl.value) ro.observe(stageEl.value);
  (window as any).__tcsFit = fit;
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", keyHandler);
  window.removeEventListener("keyup", keyUp);
  ro?.disconnect();
});

watch(
  () => ed.needFit,
  (v) => {
    if (v) setTimeout(fit, 30);
  }
);

// 字体加载完成后强制重绘一次，避免首帧用回退字体
watch(
  () => ed.svg,
  async () => {
    const map: Record<string, string> = {};
    const used = (ed.project?.items || []).map((i: any) => i.font_id).filter(Boolean);
    used.forEach((id: string) => (map[id] = ""));
    try {
      await Promise.all(
        Object.keys(map).map((id) => (document as any).fonts.load(`16px "tcs_${id}"`).catch(() => null))
      );
    } catch {
      /* ignore */
    }
  }
);

defineExpose({ fit, setZoom });
</script>

<template>
  <div class="stage" ref="stageEl" @pointerdown="onDown" @wheel.prevent="onWheel" @dblclick="onDbl">
    <div
      class="paper"
      ref="paperEl"
      :style="{
        width: px.w + 'px',
        height: px.h + 'px',
        transform: `translate(${ed.pan.x}px,${ed.pan.y}px) scale(${ed.zoom})`,
      }"
    >
      <div class="svg-host" ref="hostEl" v-html="ed.svg"></div>

      <svg class="overlay" :width="px.w" :height="px.h" :viewBox="`0 0 ${px.w} ${px.h}`">
        <g class="grid" v-if="ed.showGrid">
          <line v-for="(l, i) in gridLines" :key="i" :x1="l.x1" :y1="l.y1" :x2="l.x2" :y2="l.y2" />
        </g>
        <rect class="safe" v-if="ed.showSafe" :x="safeRect.x" :y="safeRect.y" :width="safeRect.w" :height="safeRect.h" />
        <template v-if="ed.showGuides">
          <line class="center-line" :x1="px.w / 2" y1="0" :x2="px.w / 2" :y2="px.h" />
          <line class="center-line" x1="0" :y1="px.h / 2" :x2="px.w" :y2="px.h / 2" />
        </template>
        <line class="guide" v-if="guideX !== null" :x1="guideX" y1="0" :x2="guideX" :y2="px.h" />
        <line class="guide" v-if="guideY !== null" x1="0" :y1="guideY" :x2="px.w" :y2="guideY" />

        <rect
          v-for="it in selBoxes"
          :key="it.id"
          class="sel"
          :class="{ primary: primary && it.id === primary.id }"
          :x="it.x"
          :y="it.y"
          :width="it.w"
          :height="it.h"
          :transform="`rotate(${it.rotation} ${it.x + it.w / 2} ${it.y + it.h / 2})`"
        />

        <g
          v-if="primary"
          :transform="`rotate(${primary.rotation} ${primary.x + primary.w / 2} ${primary.y + primary.h / 2})`"
        >
          <line
            class="center-line"
            :x1="primary.x + primary.w / 2"
            :y1="primary.y"
            :x2="primary.x + primary.w / 2"
            :y2="primary.y - rotOff"
          />
          <circle
            class="rot-handle"
            data-handle="rot"
            :cx="primary.x + primary.w / 2"
            :cy="primary.y - rotOff"
            :r="hs * 0.55"
          />
          <rect
            class="handle"
            data-handle="tl"
            :x="primary.x - hs / 2"
            :y="primary.y - hs / 2"
            :width="hs"
            :height="hs"
          />
          <rect
            class="handle"
            data-handle="tr"
            :x="primary.x + primary.w - hs / 2"
            :y="primary.y - hs / 2"
            :width="hs"
            :height="hs"
          />
          <rect
            class="handle"
            data-handle="bl"
            :x="primary.x - hs / 2"
            :y="primary.y + primary.h - hs / 2"
            :width="hs"
            :height="hs"
          />
          <rect
            class="handle"
            data-handle="br"
            :x="primary.x + primary.w - hs / 2"
            :y="primary.y + primary.h - hs / 2"
            :width="hs"
            :height="hs"
          />
        </g>

        <rect
          v-if="marquee"
          class="marquee"
          :x="Math.min(marquee.x0, marquee.x1)"
          :y="Math.min(marquee.y0, marquee.y1)"
          :width="Math.abs(marquee.x1 - marquee.x0)"
          :height="Math.abs(marquee.y1 - marquee.y0)"
        />
      </svg>

      <textarea
        v-if="editing"
        class="inline-edit"
        v-model="editing.text"
        :style="editStyle"
        @keydown.enter.exact.prevent="commitEdit"
        @keydown.esc.prevent="cancelEdit"
        @blur="commitEdit"
      ></textarea>
    </div>

    <div class="stage-status">
      <button class="zbtn" @click="setZoom(ed.zoom / 1.2)">−</button>
      <span class="mono">{{ Math.round(ed.zoom * 100) }}%</span>
      <button class="zbtn" @click="setZoom(ed.zoom * 1.2)">+</button>
      <button class="zbtn" @click="fit">适应</button>
      <button class="zbtn" @click="setZoom(1)">100%</button>
      <span style="opacity: 0.4">|</span>
      <button class="zbtn" :class="{ on: ed.showGrid }" @click="ed.showGrid = !ed.showGrid">网格</button>
      <button class="zbtn" :class="{ on: ed.showSafe }" @click="ed.showSafe = !ed.showSafe">安全区</button>
      <button class="zbtn" :class="{ on: ed.showGuides }" @click="ed.showGuides = !ed.showGuides">中心线</button>
      <button class="zbtn" :class="{ on: ed.snap }" @click="ed.snap = !ed.snap">吸附</button>
      <span style="opacity: 0.4">|</span>
      <span class="mono">{{ px.w }}×{{ px.h }} / {{ ed.project?.canvas?.dpi }}dpi</span>
    </div>
  </div>
</template>

<style scoped>
.zbtn.on {
  color: var(--cream);
}
</style>
