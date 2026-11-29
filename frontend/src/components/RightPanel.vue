<script setup lang="ts">
import { computed } from "vue";
import { useEditor } from "../stores/editor";
import { ui } from "../stores/ui";

const ed = useEditor();

const p = computed(() => ed.primary);
const multi = computed(() => ed.selection.length > 1);

const hex = computed(() => {
  if (!p.value) return "#ffffff";
  const [r, g, b] = p.value.color.mode === "cmyk" && p.value.color.cmyk ? cmyk2rgb(p.value.color.cmyk) : [p.value.color.rgb.r, p.value.color.rgb.g, p.value.color.rgb.b];
  return "#" + [r, g, b].map((v: number) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, "0")).join("");
});

function cmyk2rgb(c: any) {
  const k = 1 - (c.k || 0) / 100;
  return [
    (1 - (c.c || 0) / 100) * k * 255,
    (1 - (c.m || 0) / 100) * k * 255,
    (1 - (c.y || 0) / 100) * k * 255,
  ];
}

function setHex(v: string) {
  if (!p.value) return;
  const r = parseInt(v.slice(1, 3), 16);
  const g = parseInt(v.slice(3, 5), 16);
  const b = parseInt(v.slice(5, 7), 16);
  p.value.color.rgb = { r, g, b };
  p.value.color.mode = "rgb";
  ed.commit("改颜色");
  ed.refreshSvg(true);
}

function setCmyk(ch: "c" | "m" | "y" | "k", val: number) {
  if (!p.value) return;
  if (!p.value.color.cmyk) p.value.color.cmyk = { c: 0, m: 0, y: 0, k: 0 };
  p.value.color.cmyk[ch] = Number(val);
  p.value.color.mode = "cmyk";
  ed.refreshSvg(true);
}

function commitSoon(label: string) {
  ed.commit(label);
  ed.refreshSvg(true);
}

function patch(field: string, value: any, label = "修改属性") {
  for (const it of ed.selected) (it as any)[field] = value;
  ed.commit(label);
  ed.refreshSvg(true);
}

function alignCanvas(mode: "h" | "v") {
  const cw = ed.canvasPx.w;
  const ch = ed.canvasPx.h;
  for (const it of ed.selected) {
    if (mode === "h") it.x = Math.round((cw - it.w) / 2);
    else it.y = Math.round((ch - it.h) / 2);
  }
  ed.commit("居中");
  ed.refreshSvg();
}

function distribute() {
  const sel = [...ed.selected].sort((a: any, b: any) => a.x - b.x);
  if (sel.length < 3) {
    ed.notify("至少选中 3 个对象才能等间距分布", "warn");
    return;
  }
  const first = sel[0];
  const last = sel[sel.length - 1];
  const totalW = sel.reduce((s: number, i: any) => s + i.w, 0);
  const span = last.x + last.w - first.x;
  const gap = (span - totalW) / (sel.length - 1);
  let cursor = first.x;
  for (const it of sel) {
    it.x = Math.round(cursor);
    cursor += it.w + gap;
  }
  ed.commit("等间距");
  ed.refreshSvg();
}

const layers = computed(() =>
  [...(ed.project?.items || [])].sort((a: any, b: any) => b.z - a.z)
);

function renameLayer(item: any) {
  const name = prompt("图层名称", item.name || item.text.slice(0, 12));
  if (name !== null) {
    item.name = name;
    ed.commit("重命名");
  }
}

function clickLayer(id: string, e: MouseEvent) {
  if (e.shiftKey) {
    const i = ed.selection.indexOf(id);
    if (i >= 0) ed.selection.splice(i, 1);
    else ed.selection.push(id);
  } else ed.selection = [id];
}

async function refreshHistory() {
  await ed.refreshHistory();
}

const lockKeys = [
  { k: "position", label: "位置" },
  { k: "font", label: "字体" },
  { k: "color", label: "颜色" },
  { k: "size", label: "字号" },
  { k: "rotation", label: "角度" },
  { k: "direction", label: "方向" },
  { k: "effects", label: "特效" },
];
</script>

<template>
  <div class="panel right">
    <div class="tabs">
      <button :class="{ on: ed.rightTab === 'props' }" @click="ed.rightTab = 'props'">属性</button>
      <button :class="{ on: ed.rightTab === 'layers' }" @click="ed.rightTab = 'layers'">图层</button>
      <button :class="{ on: ed.rightTab === 'history' }" @click="ed.rightTab = 'history'; refreshHistory()">方案</button>
    </div>

    <!-- ============ 属性 ============ -->
    <div class="scroll" v-if="ed.rightTab === 'props'">
      <div class="empty" v-if="!p">
        选中画布上的文字<br />或用左侧列表点一下<br />
        <span style="font-size: 11px; opacity: 0.7">双击文字可直接改字</span>
      </div>

      <template v-else>
        <div class="prop-hd">
          <span class="badge">T{{ p.tier }}</span>
          <span>{{ p.display_name ? p.display_name() : p.text.slice(0, 16) }}</span>
          <span class="grow" style="flex: 1"></span>
          <span v-if="multi" style="color: var(--gold)">已选 {{ ed.selection.length }}</span>
        </div>

        <div class="sect">
          <h3>内容</h3>
          <textarea
            :value="p.text"
            rows="2"
            @input="(e) => { for (const it of ed.selected) it.text = (e.target as HTMLTextAreaElement).value; }"
            @change="commitSoon('改文字')"
          ></textarea>
        </div>

        <div class="sect">
          <h3>排版</h3>
          <div class="row">
            <label>层级</label>
            <select :value="p.tier" @change="patch('tier', Number(($event.target as HTMLSelectElement).value), '改层级')">
              <option :value="1">一级 · 大标题</option>
              <option :value="2">二级 · 次级</option>
              <option :value="3">三级 · 普通</option>
              <option :value="4">四级 · 装饰</option>
            </select>
            <button class="btn sm" @click="ed.leftTab = 'fonts'">换字体</button>
          </div>
          <div class="row">
            <label>字体</label>
            <div class="grow" style="overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--cream)">
              {{ p.font_family || p.font_id }}
            </div>
          </div>
          <div class="row">
            <label>字号</label>
            <input type="range" min="6" :max="Math.round(ed.canvasPx.h * 0.7)" step="1" :value="p.size"
              @input="(e) => { for (const it of ed.selected) it.size = Number((e.target as HTMLInputElement).value); }"
              @change="commitSoon('改字号')" />
            <input type="number" style="width: 62px" :value="Math.round(p.size)"
              @change="(e) => patch('size', Number((e.target as HTMLInputElement).value), '改字号')" />
          </div>
          <div class="row">
            <label>方向</label>
            <button class="btn sm" :class="{ on: p.direction === 'h' }" @click="patch('direction', 'h', '横排')">横排</button>
            <button class="btn sm" :class="{ on: p.direction === 'v' }" @click="patch('direction', 'v', '竖排')">竖排</button>
            <label style="margin-left: 6px">角度</label>
            <input type="number" style="width: 60px" :value="p.rotation" step="0.5"
              @change="(e) => patch('rotation', Number((e.target as HTMLInputElement).value), '改角度')" />
          </div>
          <div class="row">
            <label>字距</label>
            <input type="range" min="-0.1" max="0.4" step="0.005" :value="p.letter_spacing"
              @input="(e) => { for (const it of ed.selected) it.letter_spacing = Number((e.target as HTMLInputElement).value); }"
              @change="commitSoon('字距')" />
          </div>
          <div class="row">
            <label>行距</label>
            <input type="range" min="0.7" max="2.4" step="0.02" :value="p.line_spacing"
              @input="(e) => { for (const it of ed.selected) it.line_spacing = Number((e.target as HTMLInputElement).value); }"
              @change="commitSoon('行距')" />
          </div>
          <div class="row">
            <label>对齐</label>
            <button class="btn sm" :class="{ on: p.align === 'left' }" @click="patch('align', 'left', '对齐')">左</button>
            <button class="btn sm" :class="{ on: p.align === 'center' }" @click="patch('align', 'center', '对齐')">中</button>
            <button class="btn sm" :class="{ on: p.align === 'right' }" @click="patch('align', 'right', '对齐')">右</button>
          </div>
        </div>

        <div class="sect">
          <h3>颜色</h3>
          <div class="row">
            <input type="color" :value="hex" @input="setHex(($event.target as HTMLInputElement).value)" />
            <input type="text" class="mono grow" :value="hex.toUpperCase()"
              @change="setHex(($event.target as HTMLInputElement).value)" />
            <button class="btn sm" :class="{ on: p.color.mode === 'rgb' }" @click="p.color.mode = 'rgb'; commitSoon('色彩模式')">RGB</button>
            <button class="btn sm" :class="{ on: p.color.mode === 'cmyk' }" @click="p.color.mode = 'cmyk'; commitSoon('色彩模式')">CMYK</button>
          </div>
          <div class="row">
            <label>C</label>
            <input type="range" min="0" max="100" :value="p.color.cmyk?.c ?? 0" @input="setCmyk('c', Number(($event.target as HTMLInputElement).value))" @change="commitSoon('CMYK')" />
            <span class="mono" style="width: 30px; text-align: right">{{ Math.round(p.color.cmyk?.c ?? 0) }}</span>
          </div>
          <div class="row">
            <label>M</label>
            <input type="range" min="0" max="100" :value="p.color.cmyk?.m ?? 0" @input="setCmyk('m', Number(($event.target as HTMLInputElement).value))" @change="commitSoon('CMYK')" />
            <span class="mono" style="width: 30px; text-align: right">{{ Math.round(p.color.cmyk?.m ?? 0) }}</span>
          </div>
          <div class="row">
            <label>Y</label>
            <input type="range" min="0" max="100" :value="p.color.cmyk?.y ?? 0" @input="setCmyk('y', Number(($event.target as HTMLInputElement).value))" @change="commitSoon('CMYK')" />
            <span class="mono" style="width: 30px; text-align: right">{{ Math.round(p.color.cmyk?.y ?? 0) }}</span>
          </div>
          <div class="row">
            <label>K</label>
            <input type="range" min="0" max="100" :value="p.color.cmyk?.k ?? 0" @input="setCmyk('k', Number(($event.target as HTMLInputElement).value))" @change="commitSoon('CMYK')" />
            <span class="mono" style="width: 30px; text-align: right">{{ Math.round(p.color.cmyk?.k ?? 0) }}</span>
          </div>
          <div class="hint">CMYK 数值为权威值时，导出会按 ICC 转换；RGB 只用于屏幕预览。</div>
        </div>

        <div class="sect">
          <h3>位置与尺寸</h3>
          <div class="row">
            <label>X</label>
            <input type="number" style="width: 70px" :value="Math.round(p.x)" @change="patch('x', Number(($event.target as HTMLInputElement).value), '移动')" />
            <label>Y</label>
            <input type="number" style="width: 70px" :value="Math.round(p.y)" @change="patch('y', Number(($event.target as HTMLInputElement).value), '移动')" />
          </div>
          <div class="row">
            <label>W</label>
            <input type="number" style="width: 70px" :value="Math.round(p.w)" disabled />
            <label>H</label>
            <input type="number" style="width: 70px" :value="Math.round(p.h)" disabled />
            <span class="hint">由字号决定</span>
          </div>
          <div class="btns">
            <button class="btn sm" @click="alignCanvas('h')">水平居中</button>
            <button class="btn sm" @click="alignCanvas('v')">垂直居中</button>
            <button class="btn sm" @click="distribute">等间距</button>
          </div>
        </div>

        <div class="sect">
          <h3>排列</h3>
          <div class="btns">
            <button class="btn sm" @click="ed.reorderSelected('front')">置顶</button>
            <button class="btn sm" @click="ed.reorderSelected('up')">上移</button>
            <button class="btn sm" @click="ed.reorderSelected('down')">下移</button>
            <button class="btn sm" @click="ed.reorderSelected('back')">置底</button>
            <button class="btn sm" @click="ed.duplicateSelected()">复制</button>
            <button class="btn sm danger" @click="ed.deleteSelected()">删除</button>
          </div>
        </div>

        <div class="sect">
          <h3>锁定（重新生成时保持不动）</h3>
          <div class="lockrow">
            <label v-for="l in lockKeys" :key="l.k">
              <input type="checkbox" v-model="p.lock_flags[l.k]" @change="ed.commit('锁定')" />
              {{ l.label }}
            </label>
            <label>
              <input type="checkbox" v-model="p.locked" @change="ed.commit('锁定')" />
              整体锁定
            </label>
          </div>
        </div>
      </template>
    </div>

    <!-- ============ 图层 ============ -->
    <div class="scroll" v-if="ed.rightTab === 'layers'">
      <div class="sect">
        <h3>图层（{{ layers.length }}）</h3>
        <div class="btns">
          <button class="btn sm" @click="ed.reorderSelected('front')">置顶</button>
          <button class="btn sm" @click="ed.reorderSelected('up')">上移</button>
          <button class="btn sm" @click="ed.reorderSelected('down')">下移</button>
          <button class="btn sm" @click="ed.reorderSelected('back')">置底</button>
          <button class="btn sm" @click="ed.duplicateSelected()">复制</button>
          <button class="btn sm danger" @click="ed.deleteSelected()">删除</button>
        </div>
      </div>
      <div class="layers">
        <div
          v-for="l in layers"
          :key="l.id"
          class="layer"
          :class="{ on: ed.selection.includes(l.id) }"
          @click="clickLayer(l.id, $event)"
          @dblclick="renameLayer(l)"
        >
          <span class="eye" :class="{ off: l.hidden }" @click.stop="l.hidden = !l.hidden; ed.commit('显隐'); ed.refreshSvg()">
            {{ l.hidden ? "—" : "◉" }}
          </span>
          <span class="lk" :class="{ on: l.locked }" @click.stop="l.locked = !l.locked; ed.commit('锁定')">锁</span>
          <span class="nm" :style="{ opacity: l.hidden ? 0.4 : 1 }">{{ l.name || l.text.slice(0, 14) || "（空）" }}</span>
          <span class="tier">T{{ l.tier }}</span>
        </div>
      </div>
    </div>

    <!-- ============ 方案历史 ============ -->
    <div class="scroll" v-if="ed.rightTab === 'history'">
      <div class="sect">
        <h3>历史方案</h3>
        <div class="hint" style="margin-bottom: 8px">
          每次保存和生成都会留一份快照，最多保留最近 20 份。
        </div>
        <div class="btns">
          <button class="btn sm" @click="refreshHistory">刷新</button>
          <button class="btn sm" @click="ed.saveProject()">立即保存快照</button>
        </div>
      </div>
      <div class="layers">
        <div v-for="h in ed.historyFiles" :key="h.file" class="layer">
          <span class="nm">
            {{ h.when }} · {{ h.count }} 条 · 种子 {{ h.seed }}
            <span v-if="h.score" style="color: var(--gold)">· {{ h.score }} 分</span>
          </span>
          <button class="btn sm" @click="ed.restoreHistory(h.file)">恢复</button>
        </div>
        <div class="hint" v-if="!ed.historyFiles.length" style="padding: 14px">还没有历史方案。</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.lockrow {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 5px 8px;
}
.lockrow label {
  display: flex;
  align-items: center;
  gap: 5px;
  color: var(--dim);
  cursor: pointer;
  min-width: 0;
}
</style>
