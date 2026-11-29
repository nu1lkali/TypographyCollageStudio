<script setup lang="ts">
import { watch } from "vue";
import { useEditor } from "../stores/editor";
import { ui } from "../stores/ui";

const ed = useEditor();

watch(
  () => ui.openProjectOpen,
  (v) => {
    if (v) void ed.loadFileList();
  }
);

async function openProject(filename: string) {
  await ed.openProject(filename);
  ui.openProjectOpen = false;
}
</script>

<template>
  <div class="modal-mask" v-if="ui.openProjectOpen" @click.self="ui.openProjectOpen = false">
    <div class="modal" style="width: 460px">
      <header>
        <span>打开项目</span>
        <span style="flex: 1"></span>
        <button class="x" @click="ui.openProjectOpen = false">×</button>
      </header>
      <div class="content">
        <div class="layers">
          <div v-for="f in ed.projectFiles" :key="f.filename" class="layer" @click="openProject(f.filename)">
            <span class="nm">
              {{ f.name || f.filename }}
              <span class="hint"> · {{ f.count }} 条 · {{ f.size_kb }}KB</span>
            </span>
            <span class="hint">{{ f.modified }}</span>
          </div>
          <div class="hint" v-if="!ed.projectFiles.length" style="padding: 16px">
            还没有保存过项目。点顶部「保存」会把当前设计存成 .tcs 文件。
          </div>
        </div>
      </div>
      <footer>
        <span class="hint" style="flex: 1">项目文件位于 projects/ 目录</span>
        <button class="btn" @click="ui.openProjectOpen = false">关闭</button>
      </footer>
    </div>
  </div>
</template>
