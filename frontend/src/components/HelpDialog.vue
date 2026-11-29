<script setup lang="ts">
import { ui } from "../stores/ui";

const keys: [string, string][] = [
  ["Ctrl + Z", "撤销"],
  ["Ctrl + Y", "重做"],
  ["Ctrl + C / V", "复制 / 粘贴"],
  ["Ctrl + D", "直接复制对象"],
  ["Ctrl + A", "全选"],
  ["Delete", "删除选中"],
  ["Esc", "取消选择"],
  ["空格 + 拖动", "平移画布"],
  ["滚轮", "以光标为中心缩放"],
  ["Ctrl + 滚轮", "缩放（同滚轮）"],
  ["G", "重新生成一套排版"],
  ["双击文字", "就地改字，Enter 确认 Esc 取消"],
  ["双击空白", "在该位置新增文字"],
  ["Shift + 拖动", "单选方向约束 / 角度 15° 步进"],
];
</script>

<template>
  <div class="modal-mask" v-if="ui.helpOpen" @click.self="ui.helpOpen = false">
    <div class="modal" style="width: 470px">
      <header>
        <span>使用说明</span>
        <span style="flex: 1"></span>
        <button class="x" @click="ui.helpOpen = false">×</button>
      </header>
      <div class="content">
        <div class="sect" style="padding: 0 0 10px; border: 0">
          <h3>基本流程</h3>
          <div class="step">1. 左侧「文字」粘贴多行文案，每行一个独立对象</div>
          <div class="step">2. 「排版」选一个预设，点顶部「重新生成」</div>
          <div class="step">3. 画布上点选文字，右侧改字体、字号、颜色、角度</div>
          <div class="step">4. 满意的对象勾上锁定，再生成只重排其余部分</div>
          <div class="step">5. 顶部「导出」出 PNG/JPG/SVG，印刷用 TIFF/PDF</div>
        </div>
        <div class="sect" style="padding: 10px 0 0; border: 0">
          <h3>快捷键</h3>
          <div class="krow" v-for="k in keys" :key="k[0]">
            <span class="kbd">{{ k[0] }}</span>
            <span>{{ k[1] }}</span>
          </div>
        </div>
        <div class="hint" style="margin-top: 10px">
          所有文字都由本机真实字体渲染，排版坐标来自后端 FreeType 度量，屏幕预览与导出结果一致。
        </div>
      </div>
      <footer>
        <button class="btn" @click="ui.helpOpen = false">知道了</button>
      </footer>
    </div>
  </div>
</template>

<style scoped>
.step {
  color: var(--dim);
  line-height: 1.9;
}
.krow {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--dim);
  line-height: 2;
}
.krow .kbd {
  min-width: 110px;
}
</style>
