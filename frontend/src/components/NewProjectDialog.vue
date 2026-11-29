<script setup lang="ts">
import { reactive, watch } from "vue";
import { useEditor } from "../stores/editor";
import { ui } from "../stores/ui";
import { api } from "../services/api";

const ed = useEditor();

const form = reactive({
  name: "未命名项目",
  width_mm: 1000,
  height_mm: 400,
  dpi: 150,
  bleed_mm: 3,
  safe_mm: 10,
  color_mode: "rgb" as "rgb" | "cmyk",
  preset: "dense_newspaper",
});

const sizes = [
  { label: "100 × 40 cm", w: 1000, h: 400 },
  { label: "90 × 40 cm", w: 900, h: 400 },
  { label: "100 × 45 cm", w: 1000, h: 450 },
  { label: "120 × 50 cm", w: 1200, h: 500 },
  { label: "A3 横", w: 420, h: 297 },
  { label: "A4 竖", w: 210, h: 297 },
];

watch(
  () => ui.newProjectOpen,
  (v) => {
    if (!v) return;
    form.name = "未命名项目";
    form.preset = ed.project?.preset || "dense_newspaper";
  }
);

function pick(s: { w: number; h: number }) {
  form.width_mm = s.w;
  form.height_mm = s.h;
}

function px() {
  const w = Math.round((form.width_mm / 25.4) * form.dpi);
  const h = Math.round((form.height_mm / 25.4) * form.dpi);
  return `${w} × ${h} px`;
}

async function create() {
  try {
    const prj = await api.newProject({ ...form });
    ed.setProject(prj, true);
    ed.refreshSvg(true);
    ed.notify("已新建项目", "ok");
    ui.newProjectOpen = false;
  } catch (e: any) {
    ed.notify(`新建失败：${e.message}`, "error");
  }
}
</script>

<template>
  <div class="modal-mask" v-if="ui.newProjectOpen" @click.self="ui.newProjectOpen = false">
    <div class="modal" style="width: 460px">
      <header>
        <span>新建项目</span>
        <span style="flex: 1"></span>
        <button class="x" @click="ui.newProjectOpen = false">×</button>
      </header>
      <div class="content">
        <div class="row">
          <label>名称</label>
          <input type="text" v-model="form.name" class="grow" />
        </div>

        <div class="sect" style="padding: 8px 0 6px; border: 0">
          <h3>成品尺寸</h3>
          <div class="btns">
            <button
              v-for="s in sizes"
              :key="s.label"
              class="btn sm"
              :class="{ on: form.width_mm === s.w && form.height_mm === s.h }"
              @click="pick(s)"
            >
              {{ s.label }}
            </button>
          </div>
        </div>

        <div class="row">
          <label>宽</label>
          <input type="number" v-model.number="form.width_mm" class="grow" step="1" />
          <label>高</label>
          <input type="number" v-model.number="form.height_mm" class="grow" step="1" />
          <span class="hint">mm</span>
        </div>

        <div class="row">
          <label>DPI</label>
          <input type="number" v-model.number="form.dpi" class="grow" min="72" max="600" />
          <span class="hint mono">{{ px() }}</span>
        </div>

        <div class="row">
          <label>出血</label>
          <input type="number" v-model.number="form.bleed_mm" class="grow" step="0.5" />
          <label>安全边距</label>
          <input type="number" v-model.number="form.safe_mm" class="grow" step="1" />
        </div>

        <div class="row">
          <label>色彩模式</label>
          <select v-model="form.color_mode" class="grow">
            <option value="rgb">RGB · 屏幕</option>
            <option value="cmyk">CMYK · 印刷</option>
          </select>
        </div>

        <div class="row">
          <label>预设</label>
          <select v-model="form.preset" class="grow">
            <option v-for="p in ed.presets" :key="p.key" :value="p.key">{{ p.name }}</option>
          </select>
        </div>

        <div class="hint">新建会清空当前画布，请先保存需要保留的项目。</div>
      </div>
      <footer>
        <button class="btn" @click="ui.newProjectOpen = false">取消</button>
        <button class="btn on" @click="create">创建</button>
      </footer>
    </div>
  </div>
</template>
