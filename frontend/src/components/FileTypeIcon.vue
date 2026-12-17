<script setup>
import { computed } from 'vue'

const props = defineProps({
  name: { type: String, default: '' },
  format: { type: String, default: '' },
  small: { type: Boolean, default: false }
})

const ICON_MAP = {
  pdf: { icon: 'Reading', tone: 'red' },
  doc: { icon: 'Document', tone: 'blue' },
  docx: { icon: 'Document', tone: 'blue' },
  xls: { icon: 'Grid', tone: 'green' },
  xlsx: { icon: 'Grid', tone: 'green' },
  csv: { icon: 'Grid', tone: 'green' },
  ppt: { icon: 'DataBoard', tone: 'orange' },
  pptx: { icon: 'DataBoard', tone: 'orange' },
  txt: { icon: 'Memo', tone: 'slate' },
  md: { icon: 'Memo', tone: 'slate' },
  markdown: { icon: 'Memo', tone: 'slate' },
  html: { icon: 'Monitor', tone: 'cyan' },
  htm: { icon: 'Monitor', tone: 'cyan' },
  png: { icon: 'Picture', tone: 'emerald' },
  jpg: { icon: 'Picture', tone: 'emerald' },
  jpeg: { icon: 'Picture', tone: 'emerald' },
  gif: { icon: 'Picture', tone: 'emerald' },
  webp: { icon: 'Picture', tone: 'emerald' },
  bmp: { icon: 'Picture', tone: 'emerald' },
  zip: { icon: 'Box', tone: 'amber' },
  rar: { icon: 'Box', tone: 'amber' },
  '7z': { icon: 'Box', tone: 'amber' },
  mp3: { icon: 'Headset', tone: 'violet' },
  wav: { icon: 'Headset', tone: 'violet' },
  m4a: { icon: 'Headset', tone: 'violet' },
  mp4: { icon: 'Film', tone: 'pink' },
  mov: { icon: 'Film', tone: 'pink' },
  webm: { icon: 'Film', tone: 'pink' }
}

const ext = computed(() => {
  const fmt = String(props.format || '').replace(/^\./, '').trim().toLowerCase()
  if (fmt) return fmt
  const raw = String(props.name || '')
  const idx = raw.lastIndexOf('.')
  return idx >= 0 ? raw.slice(idx + 1).toLowerCase() : ''
})

const info = computed(() => ICON_MAP[ext.value] || { icon: 'Files', tone: 'slate' })
</script>

<template>
  <span
    class="file-type-icon"
    :class="[`tone-${info.tone}`, { small }]"
    :title="ext ? ext.toUpperCase() + ' 文件' : '文件'"
  >
    <el-icon><component :is="info.icon" /></el-icon>
  </span>
</template>

<style scoped>
.file-type-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  border-radius: 9px;
  font-size: 17px;
}
.file-type-icon.small {
  width: 24px;
  height: 24px;
  border-radius: 7px;
  font-size: 14px;
}
.tone-red {
  color: #ef4444;
  background: rgba(239, 68, 68, 0.12);
}
.tone-blue {
  color: #3b82f6;
  background: rgba(59, 130, 246, 0.12);
}
.tone-green {
  color: #10b981;
  background: rgba(16, 185, 129, 0.12);
}
.tone-orange {
  color: #f97316;
  background: rgba(249, 115, 22, 0.13);
}
.tone-slate {
  color: #64748b;
  background: rgba(100, 116, 139, 0.13);
}
.tone-cyan {
  color: #0891b2;
  background: rgba(8, 145, 178, 0.12);
}
.tone-emerald {
  color: #059669;
  background: rgba(5, 150, 105, 0.12);
}
.tone-amber {
  color: #d97706;
  background: rgba(217, 119, 6, 0.13);
}
.tone-violet {
  color: #8b5cf6;
  background: rgba(139, 92, 246, 0.13);
}
.tone-pink {
  color: #db2777;
  background: rgba(219, 39, 119, 0.12);
}
</style>
