<script setup lang="ts">
import { computed, ref } from "vue";
import { useEditor } from "../stores/editor";
import { ui } from "../stores/ui";

const ed = useEditor();
const seedInput = ref<string>("");

const score = computed(() => ed.score || ed.project?.generator?.score || 0);
const scoreTone = computed(() => (score.value >= 80 ? "ok" : score.value >= 65 ? "warn" : "err"));

function regenerate() {
  ed.generate();
}

function applySeed() {
  const v = parseInt(seedInput.value, 10);
  if (!Number.isNaN(v)) {
    ed.project.seed = v;
    ed.generate(v);
  }
  seedInput.value = "";
}

function randomSeed() {
  const v = Math.floor(Math.random() * 999999);
  ed.project.seed = v;
  ed.generate(v);
}
</script>

<template>
  <div class="topbar">
    <div class="brand">Typography Collage Studio <small>中文复古拼贴</small></div>

    <button class="tbtn" @click="ui.newProjectOpen = true">新建</button>
    <button class="tbtn" @click="ui.openProjectOpen = true; ed.loadFileList()">打开</button>
    <button class="tbtn" @click="ed.saveProject()">保存</button>
    <div class="sep"></div>
    <button class="tbtn" :disabled="!ed.canUndo" title="Ctrl+Z" @click="ed.undo()">撤销</button>
    <button class="tbtn" :disabled="!ed.canRedo" title="Ctrl+Y" @click="ed.redo()">重做</button>
    <div class="sep"></div>
    <button class="tbtn ghost" :disabled="!!ed.busy" @click="regenerate">重新生成</button>
    <input
      class="seed"
      type="text"
      :placeholder="'种子 ' + (ed.project?.seed ?? '')"
      v-model="seedInput"
      @keydown.enter="applySeed"
      title="输入随机种子后回车，可复现同一套排版"
    />
    <button class="tbtn" title="随机换一个种子" @click="randomSeed">换一批</button>

    <div class="spacer"></div>

    <span class="meta" v-if="ed.project">
      <span class="score" :class="scoreTone">{{ Math.round(score) }}</span>
      <span class="dim">分</span>
      <span class="dim">·</span>
      <span class="dim">{{ ed.project.items.length }} 条文字</span>
      <span class="dim" v-if="ed.genMs">· {{ ed.genMs }}ms</span>
    </span>

    <button class="tbtn primary" @click="ui.exportOpen = true">导出</button>
    <button class="tbtn" title="快捷键与说明" @click="ui.helpOpen = true">?</button>
  </div>
</template>

<style scoped>
.seed {
  width: 96px;
  height: 26px;
  background: var(--panel2);
}
.meta {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-right: 10px;
  font-size: 11.5px;
}
.score {
  font-weight: 500;
  font-size: 13px;
}
.score.ok {
  color: #8fc46a;
}
.score.warn {
  color: var(--warn);
}
.score.err {
  color: var(--err);
}
.dim {
  color: var(--dim2);
}
</style>
