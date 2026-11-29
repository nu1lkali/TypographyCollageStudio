<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { useEditor } from "../stores/editor";
import { ui } from "../stores/ui";
import { api } from "../services/api";

const ed = useEditor();

const form = reactive({
  format: "png",
  dpi: 150,
  color_mode: "rgb" as "rgb" | "cmyk",
  include_bleed: false,
  crop_marks: false,
  transparent: false,
  quality: 92,
  svg_text_mode: "text" as "text" | "outline",
  pdf_raster: true,
  icc_profile: "" as string,
  filename: "",
  soft_proof: false,
});

const busy = ref(false);
const pre = ref<any>(null);
const result = ref<any>(null);
let timer: any = null;

const isRaster = computed(() => ["png", "jpg", "tiff"].includes(form.format));
const supportCmyk = computed(() => ["tiff", "pdf"].includes(form.format));

const cmykProfiles = computed(() => (ed.profiles || []).filter((p: any) => p.space === "CMYK"));
const rgbProfiles = computed(() => (ed.profiles || []).filter((p: any) => p.space === "RGB"));

function open() {
  if (!ed.project) return;
  form.dpi = ed.project.canvas.dpi;
  form.color_mode = ed.project.color_mode;
  form.filename = "";
  result.value = null;
  if (!form.icc_profile) {
    const list = form.color_mode === "cmyk" ? cmykProfiles.value : rgbProfiles.value;
    form.icc_profile = list.length ? list[0].path : "";
  }
  void runPreflight();
}

watch(
  () => ui.exportOpen,
  (v) => {
    if (v) open();
  }
);

watch(
  () => [form.format, form.dpi, form.color_mode, form.include_bleed, form.crop_marks, form.icc_profile],
  () => {
    if (!ui.exportOpen) return;
    clearTimeout(timer);
    timer = setTimeout(runPreflight, 180);
  }
);

function options() {
  return {
    format: form.format,
    dpi: form.dpi,
    color_mode: supportCmyk.value ? form.color_mode : "rgb",
    include_bleed: form.include_bleed,
    crop_marks: form.crop_marks,
    transparent: form.format === "png" ? form.transparent : false,
    quality: form.quality,
    svg_text_mode: form.svg_text_mode,
    pdf_raster: form.pdf_raster,
    icc_profile: form.icc_profile || null,
    filename: form.filename || null,
    soft_proof: form.soft_proof,
  };
}

async function runPreflight() {
  if (!ed.project) return;
  try {
    pre.value = await api.preflight(ed.project, options());
  } catch (e: any) {
    pre.value = { ok: false, items: [{ level: "error", message: e.message }], output_px: [0, 0] };
  }
}

async function doExport() {
  if (!ed.project || busy.value) return;
  busy.value = true;
  try {
    const res: any = await api.exportProject(ed.project, options());
    result.value = res;
    ed.lastExport = res;
    ed.notify(`导出完成：${res.filename}`, "ok");
  } catch (e: any) {
    ed.notify(`导出失败：${e.message}`, "error");
  } finally {
    busy.value = false;
  }
}

function close() {
  ui.exportOpen = false;
}

function download() {
  if (!result.value) return;
  window.open(api.downloadUrl(result.value.filename), "_blank");
}
</script>

<template>
  <div class="modal-mask" v-if="ui.exportOpen" @click.self="close">
    <div class="modal" style="width: 520px">
      <header>
        <span>导出</span>
        <span class="grow" style="flex: 1"></span>
        <button class="x" @click="close">×</button>
      </header>
      <div class="content">
        <div class="row">
          <label>格式</label>
          <select v-model="form.format" class="grow">
            <option value="png">PNG · 无损 / 透明</option>
            <option value="jpg">JPG · 有损压缩</option>
            <option value="svg">SVG · 矢量 / 可再编辑</option>
            <option value="tiff">TIFF · 印刷 CMYK</option>
            <option value="pdf">PDF · 印刷交付</option>
          </select>
        </div>

        <div class="row" v-if="isRaster">
          <label>DPI</label>
          <input type="number" v-model.number="form.dpi" class="grow" min="36" max="1200" />
          <span class="hint mono" v-if="pre">→ {{ pre.output_px[0] }}×{{ pre.output_px[1] }}px</span>
        </div>

        <div class="row" v-if="supportCmyk">
          <label>色彩</label>
          <select v-model="form.color_mode" class="grow">
            <option value="rgb">RGB</option>
            <option value="cmyk">CMYK</option>
          </select>
        </div>

        <div class="row" v-if="supportCmyk && form.color_mode === 'cmyk'">
          <label>ICC</label>
          <select v-model="form.icc_profile" class="grow">
            <option value="">（未指定）</option>
            <option v-for="p in cmykProfiles" :key="p.path" :value="p.path">{{ p.description || p.name }}</option>
          </select>
        </div>
        <div class="hint" v-if="supportCmyk && form.color_mode === 'cmyk' && !cmykProfiles.length">
          未在本机找到 CMYK ICC。可把印厂给的 .icc 放进 data/icc/ 目录后刷新。
        </div>

        <div class="row" v-if="form.format === 'pdf' || form.format === 'tiff'">
          <label style="min-width: 64px">
            <input type="checkbox" v-model="form.include_bleed" /> 含出血
          </label>
          <label style="min-width: 64px">
            <input type="checkbox" v-model="form.crop_marks" /> 裁切线
          </label>
        </div>

        <div class="row" v-if="form.format === 'png'">
          <label style="min-width: 64px">
            <input type="checkbox" v-model="form.transparent" /> 透明背景
          </label>
        </div>

        <div class="row" v-if="form.format === 'jpg'">
          <label>质量</label>
          <input type="range" min="50" max="100" v-model.number="form.quality" class="grow" />
          <span class="mono">{{ form.quality }}</span>
        </div>

        <div class="row" v-if="form.format === 'svg'">
          <label>文字</label>
          <select v-model="form.svg_text_mode" class="grow">
            <option value="text">保留文本（可再编辑）</option>
            <option value="outline">转曲（跨机器一致）</option>
          </select>
        </div>

        <div class="row" v-if="form.format === 'pdf'">
          <label>内容</label>
          <select v-model="form.pdf_raster" class="grow">
            <option :value="true">栅格化 CMYK（做旧与纹理一致）</option>
            <option :value="false">矢量文字（可编辑，无做旧）</option>
          </select>
        </div>

        <div class="row">
          <label>文件名</label>
          <input type="text" v-model="form.filename" class="grow" :placeholder="ed.project?.name || '未命名'" />
        </div>

        <div class="sect" style="padding: 8px 0 0; border: 0" v-if="pre">
          <h3>导出前检查</h3>
          <div class="pre-line">
            <span :class="pre.ok ? 'ok' : 'err'">{{ pre.ok ? "通过" : "有问题" }}</span>
            <span class="dim">· {{ pre.color_mode }} · {{ pre.dpi }}dpi · {{ pre.output_px[0] }}×{{ pre.output_px[1] }}</span>
          </div>
          <div v-for="(w, i) in pre.items" :key="i" class="pre-item" :class="w.level">
            {{ w.level === "error" ? "！" : "·" }} {{ w.message }}
          </div>
          <div class="pre-item" v-if="!pre.items.length">没有发现明显问题。</div>
        </div>

        <div class="sect" style="padding: 8px 0 0; border: 0" v-if="result">
          <h3>导出完成</h3>
          <div class="pre-line">
            <span class="ok">{{ result.filename }}</span>
          </div>
          <div class="hint mono">
            {{ result.width }}×{{ result.height }} · {{ result.color_mode }} · {{ result.dpi }}dpi ·
            ICC {{ result.icc_embedded ? "已嵌入" : "未嵌入" }} · {{ result.elapsed_ms }}ms
          </div>
          <div v-for="(w, i) in result.warnings" :key="i" class="pre-item warn">{{ w }}</div>
          <div class="btns" style="margin-top: 7px">
            <button class="btn" @click="download">打开文件</button>
          </div>
        </div>
      </div>
      <footer>
        <span class="hint" style="flex: 1">{{ ed.lastExport ? "上次：" + ed.lastExport.filename : "" }}</span>
        <button class="btn" @click="close">关闭</button>
        <button class="btn on" :disabled="busy || (pre && !pre.ok)" @click="doExport">
          {{ busy ? "导出中…" : "导出" }}
        </button>
      </footer>
    </div>
  </div>
</template>

<style scoped>
.pre-line {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-bottom: 4px;
}
.ok {
  color: var(--ok);
}
.err {
  color: var(--err);
}
.dim {
  color: var(--dim2);
}
.pre-item {
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--dim);
}
.pre-item.warn {
  color: var(--warn);
}
.pre-item.error {
  color: var(--err);
}
</style>
