<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useEditor, SAMPLE_LINES } from "../stores/editor";
import { api } from "../services/api";

const ed = useEditor();
const batch = ref("");
const fileInput = ref<HTMLInputElement | null>(null);
const uploading = ref(false);
const assignTier = ref(3);

const previewText = computed(() => {
  const p = ed.primary;
  return p && p.text ? p.text.slice(0, 8) : "复古中文拼贴";
});

const filtered = computed(() => {
  const q = ed.textQuery.trim().toLowerCase();
  const list = [...(ed.project?.items || [])].sort((a: any, b: any) => a.z - b.z);
  if (!q) return list;
  return list.filter((i: any) => i.text.toLowerCase().includes(q));
});

const selectedIds = computed(() => new Set(ed.selection));

// 清空画布是破坏性操作，点两次才执行：第一次变成「确认清空？」，4 秒没点就退回
const confirmClear = ref(false);
let clearTimer: number | undefined;

function askClear() {
  confirmClear.value = true;
  if (clearTimer) window.clearTimeout(clearTimer);
  clearTimer = window.setTimeout(() => (confirmClear.value = false), 4000);
}

function doClear() {
  if (clearTimer) window.clearTimeout(clearTimer);
  confirmClear.value = false;
  ed.clearCanvas();
}

function addBatch() {
  if (!batch.value.trim()) return;
  ed.addLines(batch.value, assignTier.value);
  batch.value = "";
}

function loadSample() {
  batch.value = SAMPLE_LINES.join("\n");
}

function onFile(e: Event) {
  const f = (e.target as HTMLInputElement).files?.[0];
  if (!f) return;
  const reader = new FileReader();
  reader.onload = () => {
    batch.value = String(reader.result || "");
    if (batch.value.trim()) addBatch();
  };
  reader.readAsText(f, "utf-8");
  (e.target as HTMLInputElement).value = "";
}

function clickItem(id: string, e: MouseEvent) {
  if (e.shiftKey) {
    const i = ed.selection.indexOf(id);
    if (i >= 0) ed.selection.splice(i, 1);
    else ed.selection.push(id);
  } else {
    ed.selection = [id];
  }
}

function delItems(ids: string[]) {
  ed.selection = ids;
  ed.deleteSelected();
}

function toggleHidden(item: any) {
  item.hidden = !item.hidden;
  ed.commit("显隐");
  ed.refreshSvg();
}

function toggleLock(item: any) {
  item.locked = !item.locked;
  ed.commit("锁定");
}

function setTier(t: number) {
  for (const it of ed.selected) it.tier = t;
  ed.commit("设置层级");
  ed.refreshSvg();
}

async function searchFonts() {
  await ed.loadFonts();
}

function pickFont(font: any) {
  if (!ed.selection.length) {
    ed.notify("先在画布或列表里选中文字", "warn");
    return;
  }
  for (const it of ed.selected) {
    it.font_id = font.id;
    it.font_family = font.display_name;
    it.fallback_ids = [];
  }
  ed.commit("换字体");
  ed.refreshSvg(true);
}

async function uploadFont(e: Event) {
  const f = (e.target as HTMLInputElement).files?.[0];
  if (!f) return;
  uploading.value = true;
  try {
    await api.uploadFont(f);
    await ed.loadFonts();
    ed.notify("字体已导入", "ok");
  } catch (err: any) {
    ed.notify(`导入失败：${err.message}`, "error");
  } finally {
    uploading.value = false;
    (e.target as HTMLInputElement).value = "";
  }
}

function applyPreset(key: string) {
  ed.project.preset = key;
  ed.generate();
}

const bg = computed(() => ed.project?.background);

watch(
  () => ed.leftTab,
  (t) => {
    if (t === "fonts" && !ed.fontList.length) ed.loadFonts();
  }
);
</script>

<template>
  <div class="panel left">
    <div class="tabs">
      <button :class="{ on: ed.leftTab === 'text' }" @click="ed.leftTab = 'text'">文字</button>
      <button :class="{ on: ed.leftTab === 'fonts' }" @click="ed.leftTab = 'fonts'">字体</button>
      <button :class="{ on: ed.leftTab === 'layout' }" @click="ed.leftTab = 'layout'">排版</button>
      <button :class="{ on: ed.leftTab === 'effects' }" @click="ed.leftTab = 'effects'">效果</button>
    </div>

    <!-- ============ 文字 ============ -->
    <div class="scroll" v-if="ed.leftTab === 'text'">
      <div class="sect">
        <h3>批量录入</h3>
        <textarea v-model="batch" rows="4" placeholder="一行一条，粘贴进来后点下面的按钮&#10;每行会生成一个独立的可编辑文字对象"></textarea>
        <div class="row" style="margin-top: 7px">
          <select v-model.number="assignTier" style="width: 96px">
            <option :value="1">一级 · 大标题</option>
            <option :value="2">二级 · 次级</option>
            <option :value="3">三级 · 普通</option>
            <option :value="4">四级 · 装饰</option>
          </select>
          <button class="btn grow" @click="addBatch">添加为 {{ batch.split('\n').filter((s) => s.trim()).length || 0 }} 条</button>
        </div>
        <div class="btns" style="margin-top: 6px">
          <button class="btn sm" @click="fileInput?.click()">导入 TXT</button>
          <button class="btn sm" @click="loadSample">示例文案</button>
          <button class="btn sm" @click="ed.addItemAt()">+ 单条</button>
          <button
            v-if="!confirmClear"
            class="btn sm danger"
            title="清空画布上的所有文字（可撤销）"
            @click="askClear"
          >清空画布</button>
          <button v-else class="btn sm danger on" title="再点一次确认" @click="doClear">确认清空？</button>
          <input ref="fileInput" type="file" accept=".txt,text/plain" style="display: none" @change="onFile" />
        </div>
      </div>

      <div class="sect">
        <h3>
          文字对象
          <span style="float: right; color: var(--dim2); letter-spacing: 0">
            {{ filtered.length }} / {{ ed.project?.items.length || 0 }}
          </span>
        </h3>
        <input type="text" v-model="ed.textQuery" placeholder="搜索文字…" style="margin-bottom: 7px" />
        <div class="btns">
          <button class="btn sm" :disabled="!ed.selection.length" @click="setTier(1)">设为一级</button>
          <button class="btn sm" :disabled="!ed.selection.length" @click="setTier(2)">二级</button>
          <button class="btn sm" :disabled="!ed.selection.length" @click="setTier(3)">三级</button>
          <button class="btn sm danger" :disabled="!ed.selection.length" @click="delItems([...ed.selection])">删除</button>
        </div>
      </div>

      <div class="tlist">
        <div
          v-for="it in filtered"
          :key="it.id"
          class="titem"
          :class="{ on: selectedIds.has(it.id) }"
          @click="clickItem(it.id, $event)"
        >
          <span class="tier">T{{ it.tier }}</span>
          <span class="txt" :style="{ opacity: it.hidden ? 0.4 : 1 }">{{ it.text || "（空）" }}</span>
          <span class="ico" :class="{ on: it.locked }" :title="it.locked ? '已锁定' : '锁定'" @click.stop="toggleLock(it)">锁</span>
          <span class="ico" :title="it.hidden ? '显示' : '隐藏'" @click.stop="toggleHidden(it)">{{ it.hidden ? "关" : "显" }}</span>
        </div>
        <div class="hint" v-if="!filtered.length" style="padding: 14px">
          还没有文字。左上角粘一批进来，或者点「示例文案」先看看效果。
        </div>
      </div>
    </div>

    <!-- ============ 字体 ============ -->
    <div class="scroll" v-if="ed.leftTab === 'fonts'">
      <div class="sect">
        <div class="row">
          <input type="text" v-model="ed.fontQuery" placeholder="搜索字体…" @keydown.enter="searchFonts" />
          <button class="btn sm" @click="searchFonts">搜索</button>
        </div>
        <div class="row">
          <select v-model="ed.fontCat" @change="searchFonts">
            <option value="">全部分类</option>
            <option v-for="c in ed.fontCats" :key="c.key" :value="c.key">{{ c.label }}（{{ c.count }}）</option>
          </select>
        </div>
        <div class="row">
          <label style="display: flex; align-items: center; gap: 5px; min-width: 0">
            <input type="checkbox" v-model="ed.fontCjkOnly" @change="searchFonts" /> 只看中文字体
          </label>
          <button class="btn sm" :disabled="uploading" @click="$refs.fontUp?.click()">上传字体</button>
          <input ref="fontUp" type="file" accept=".ttf,.otf,.ttc" style="display: none" @change="uploadFont" />
        </div>
        <div class="hint">预览用的是你当前选中文字的真实内容；点一行就套用到选中对象。</div>
      </div>

      <div class="font-list">
        <div
          v-for="f in ed.fontList"
          :key="f.id"
          class="font-row"
          :class="{ on: ed.primary && ed.primary.font_id === f.id }"
          @click="pickFont(f)"
        >
          <div class="meta">
            <div class="fn">{{ f.display_name }}</div>
            <div class="fs">{{ f.category_label }} · {{ f.weight }} · {{ f.is_cjk ? "中文" : "西文" }}</div>
            <img class="prev" :src="api.fontPreviewUrl(f.id, previewText, 30)" loading="lazy" alt="" />
          </div>
        </div>
        <div class="hint" v-if="!ed.fontList.length" style="padding: 14px">
          没找到字体。可以点「设置 → 重新扫描字体」。
        </div>
      </div>
    </div>

    <!-- ============ 排版 ============ -->
    <div class="scroll" v-if="ed.leftTab === 'layout'">
      <div class="sect">
        <h3>排版预设</h3>
        <div class="preset-grid">
          <div
            v-for="p in ed.presets"
            :key="p.key"
            class="preset"
            :class="{ on: ed.project?.preset === p.key }"
            @click="applyPreset(p.key)"
          >
            <div class="pn">{{ p.name }}</div>
            <div class="pd">{{ p.description }}</div>
            <div class="swatches">
              <i v-for="(c, i) in p.palette.slice(0, 5)" :key="i" :style="{ background: c }"></i>
            </div>
          </div>
        </div>
      </div>

      <div class="sect">
        <h3>随机与候选</h3>
        <div class="row">
          <label>种子</label>
          <input type="number" v-model.number="ed.project.seed" class="grow" />
          <button class="btn sm" @click="ed.generate()">生成</button>
        </div>
        <div class="row">
          <label>候选</label>
          <input type="range" min="1" max="40" v-model.number="ed.candidates" />
          <span class="mono" style="width: 22px; text-align: right">{{ ed.candidates }}</span>
        </div>
        <div class="row">
          <label style="display: flex; align-items: center; gap: 5px; min-width: 0">
            <input type="checkbox" v-model="ed.respectLocks" /> 重新生成时尊重锁定
          </label>
        </div>
        <div class="hint">同样的文字 + 预设 + 种子，会得到同一套排版。</div>
      </div>

      <div class="sect">
        <h3>局部重设（只影响选中对象）</h3>
        <div class="btns">
          <button class="btn sm" @click="ed.redesign(['font'])">换字体</button>
          <button class="btn sm" @click="ed.redesign(['color'])">换颜色</button>
          <button class="btn sm" @click="ed.redesign(['size'])">换字号</button>
          <button class="btn sm" @click="ed.redesign(['position'])">换位置</button>
          <button class="btn sm" @click="ed.redesign(['rotation'])">换角度</button>
          <button class="btn sm" @click="ed.redesign(['direction'])">横/竖</button>
          <button class="btn sm" @click="ed.redesign(['effects'])">换特效</button>
          <button class="btn sm" @click="ed.redesign(['font', 'color', 'size', 'rotation', 'effects'])">整体重设计</button>
        </div>
      </div>

      <div class="sect">
        <h3>画布尺寸</h3>
        <div class="row">
          <label>宽</label>
          <input type="number" v-model.number="ed.project.canvas.width_mm" class="grow" @change="ed.refreshSvg(true)" />
          <label>高</label>
          <input type="number" v-model.number="ed.project.canvas.height_mm" class="grow" @change="ed.refreshSvg(true)" />
        </div>
        <div class="row">
          <label>DPI</label>
          <input type="number" v-model.number="ed.project.canvas.dpi" class="grow" @change="ed.refreshSvg(true)" />
          <label>出血</label>
          <input type="number" v-model.number="ed.project.canvas.bleed_mm" class="grow" step="0.5" />
        </div>
        <div class="html-hint hint">单位 mm。改完尺寸后建议重新生成一次排版。</div>
      </div>
    </div>

    <!-- ============ 效果 ============ -->
    <div class="scroll" v-if="ed.leftTab === 'effects'">
      <div class="sect" v-if="bg">
        <h3>背景与纸张</h3>
        <div class="row">
          <label>底色</label>
          <input type="color" :value="'#' + [bg.color.rgb.r, bg.color.rgb.g, bg.color.rgb.b].map((v) => v.toString(16).padStart(2, '0')).join('')"
            @input="(e) => { const v = (e.target as HTMLInputElement).value; bg.color.rgb = { r: parseInt(v.slice(1,3),16), g: parseInt(v.slice(3,5),16), b: parseInt(v.slice(5,7),16) }; ed.refreshSvg(); }" />
          <span class="hint">颗粒</span>
          <input type="range" min="0" max="1" step="0.01" v-model.number="bg.grain" @change="ed.refreshSvg(true)" />
        </div>
        <div class="row">
          <label>噪点</label>
          <input type="range" min="0" max="1" step="0.01" v-model.number="bg.noise" @change="ed.refreshSvg(true)" />
        </div>
        <div class="row">
          <label>污渍</label>
          <input type="range" min="0" max="1" step="0.01" v-model.number="bg.stains" @change="ed.refreshSvg(true)" />
        </div>
        <div class="row">
          <label>划痕</label>
          <input type="range" min="0" max="1" step="0.01" v-model.number="bg.scratches" @change="ed.refreshSvg(true)" />
        </div>
        <div class="row">
          <label>边缘</label>
          <input type="range" min="0" max="1" step="0.01" v-model.number="bg.vignette" @change="ed.refreshSvg(true)" />
        </div>
      </div>

      <div class="sect">
        <h3>文字特效</h3>
        <div class="hint" v-if="!ed.primary" style="margin-bottom: 8px">先选中一个文字对象。</div>
        <template v-if="ed.primary">
          <div class="row">
            <label>磨损</label>
            <input type="range" min="0" max="1" step="0.01" v-model.number="ed.primary.effects.wear" @change="ed.commit('特效'); ed.refreshSvg(true)" />
          </div>
          <div class="row">
            <label>颗粒</label>
            <input type="range" min="0" max="1" step="0.01" v-model.number="ed.primary.effects.grain" @change="ed.commit('特效'); ed.refreshSvg(true)" />
          </div>
          <div class="row">
            <label>缺墨</label>
            <input type="range" min="0" max="1" step="0.01" v-model.number="ed.primary.effects.ink_loss" @change="ed.commit('特效'); ed.refreshSvg(true)" />
          </div>
          <div class="row">
            <label>错位</label>
            <input type="range" min="0" max="1" step="0.01" v-model.number="ed.primary.effects.misregistration" @change="ed.commit('特效'); ed.refreshSvg(true)" />
          </div>
          <div class="row">
            <label>阴影</label>
            <input type="range" min="0" max="1" step="0.01" v-model.number="ed.primary.effects.shadow" @change="ed.commit('特效'); ed.refreshSvg(true)" />
          </div>
          <div class="row">
            <label>描边</label>
            <input type="range" min="0" max="0.08" step="0.002" v-model.number="ed.primary.effects.stroke" @change="ed.commit('特效'); ed.refreshSvg(true)" />
          </div>
          <div class="btns" style="margin-top: 4px">
            <button class="btn sm" @click="ed.primary.effects = { wear: 0, grain: 0, ink_loss: 0, shadow: 0, shadow_offset: 0.05, stroke: 0, misregistration: 0, opacity: 1 }; ed.commit('清空特效'); ed.refreshSvg(true)">清空</button>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.preset-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
}
.preset {
  border: 1px solid var(--line);
  border-radius: 5px;
  padding: 6px 7px;
  cursor: pointer;
  background: var(--panel2);
}
.preset:hover {
  border-color: var(--line2);
}
.preset.on {
  border-color: var(--red);
  background: #2a221d;
}
.pn {
  font-size: 12px;
  color: var(--cream);
  margin-bottom: 2px;
}
.pd {
  font-size: 10.5px;
  color: var(--dim2);
  line-height: 1.4;
  height: 29px;
  overflow: hidden;
}
.swatches {
  display: flex;
  gap: 2px;
  margin-top: 4px;
}
.swatches i {
  width: 10px;
  height: 10px;
  border-radius: 2px;
  display: block;
}
.html-hint {
  margin-top: 4px;
}
</style>
