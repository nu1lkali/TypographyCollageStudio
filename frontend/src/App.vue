<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from "vue";
import TopBar from "./components/TopBar.vue";
import LeftPanel from "./components/LeftPanel.vue";
import CanvasStage from "./components/CanvasStage.vue";
import RightPanel from "./components/RightPanel.vue";
import ExportDialog from "./components/ExportDialog.vue";
import NewProjectDialog from "./components/NewProjectDialog.vue";
import OpenProjectDialog from "./components/OpenProjectDialog.vue";
import HelpDialog from "./components/HelpDialog.vue";
import { useEditor } from "./stores/editor";
import { ui } from "./stores/ui";

const ed = useEditor();
let clipboard: any[] = [];

const uid = (p = "it") => `${p}_${Math.random().toString(36).slice(2, 11)}`;

function isTyping(e: KeyboardEvent) {
  const t = e.target as HTMLElement | null;
  if (!t) return false;
  return t.tagName === "INPUT" || t.tagName === "TEXTAREA" || (t as any).isContentEditable === true;
}

function pasteClipboard() {
  if (!clipboard.length || !ed.project) return;
  const baseZ = ed.project.items.reduce((m: number, i: any) => Math.max(m, i.z), 0);
  const added: string[] = [];
  clipboard.forEach((src: any, idx: number) => {
    const copy = JSON.parse(JSON.stringify(src));
    copy.id = uid();
    copy.z = baseZ + idx + 1;
    copy.x = Math.round(src.x + src.size * 0.12);
    copy.y = Math.round(src.y + src.size * 0.12);
    copy.locked = false;
    ed.project.items.push(copy);
    added.push(copy.id);
  });
  ed.selection = added;
  ed.commit("粘贴");
  ed.refreshSvg();
}

function onKeydown(e: KeyboardEvent) {
  const ctrl = e.ctrlKey || e.metaKey;
  const key = e.key.toLowerCase();

  if (isTyping(e)) {
    if (e.key === "Escape") (e.target as HTMLElement)?.blur();
    return;
  }
  if (!ed.project) return;

  if (ctrl && key === "z") {
    e.preventDefault();
    if (e.shiftKey) ed.redo();
    else ed.undo();
    return;
  }
  if (ctrl && key === "y") {
    e.preventDefault();
    ed.redo();
    return;
  }
  if (ctrl && key === "s") {
    e.preventDefault();
    ed.saveProject();
    return;
  }
  if (ctrl && key === "c") {
    e.preventDefault();
    clipboard = JSON.parse(JSON.stringify(ed.selected));
    if (clipboard.length) ed.notify(`已复制 ${clipboard.length} 个对象`, "ok");
    return;
  }
  if (ctrl && key === "v") {
    e.preventDefault();
    pasteClipboard();
    return;
  }
  if (ctrl && key === "d") {
    e.preventDefault();
    ed.duplicateSelected();
    return;
  }
  if (ctrl && key === "a") {
    e.preventDefault();
    ed.selection = ed.project.items.map((i: any) => i.id);
    return;
  }
  if (e.key === "Delete" || e.key === "Backspace") {
    if (!ed.selection.length) return;
    e.preventDefault();
    ed.deleteSelected();
    return;
  }
  if (e.key === "Escape") {
    ed.selection = [];
    return;
  }
  if (key === "g" && !ctrl) {
    e.preventDefault();
    ed.generate();
  }
}

function onDragOver(e: DragEvent) {
  if (e.dataTransfer?.types.includes("Files")) e.preventDefault();
}

function onDrop(e: DragEvent) {
  const f = e.dataTransfer?.files?.[0];
  if (!f || !ed.project) return;
  if (!/\.(txt|md|csv)$/i.test(f.name)) return;
  e.preventDefault();
  const reader = new FileReader();
  reader.onload = () => {
    ed.addLines(String(reader.result || ""), 3);
    ed.notify(`已导入 ${f.name}`, "ok");
  };
  reader.readAsText(f, "utf-8");
}

const busyText = computed(() => ed.busy);
const warnings = computed(() => ed.warnings);

onMounted(() => {
  void ed.init();
  window.addEventListener("keydown", onKeydown);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
});
</script>

<template>
  <div class="app" @dragover="onDragOver" @drop="onDrop">
    <TopBar />

    <div class="warn-bar" v-if="warnings.length">
      <span>{{ warnings.join("；") }}</span>
      <button class="x" @click="ed.warnings = []">×</button>
    </div>

    <div class="body">
      <LeftPanel />
      <CanvasStage v-if="ed.project" />
      <div class="stage-boot" v-else>
        <div class="spin"></div>
        <div>正在启动本地排版服务…</div>
      </div>
      <RightPanel />
    </div>

    <div class="busy-pill" v-if="busyText">
      <span class="spin"></span>{{ busyText }}
    </div>

    <div class="toast" :class="ed.toastTone" v-if="ed.toast">{{ ed.toast }}</div>

    <ExportDialog />
    <NewProjectDialog />
    <OpenProjectDialog />
    <HelpDialog />
  </div>
</template>

<style scoped>
.warn-bar {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px 12px;
  background: #2a231a;
  border-bottom: 1px solid var(--line);
  color: var(--warn);
  font-size: 11.5px;
}
.warn-bar .x {
  margin-left: auto;
}
.stage-boot {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  color: var(--dim);
  background: var(--bg);
}
</style>
