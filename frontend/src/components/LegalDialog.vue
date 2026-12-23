<script setup>
import { computed, ref, watch } from 'vue'
import {
  DATA_STORAGE_TERMS,
  LEGAL_DOCUMENTS,
  LEGAL_EFFECTIVE_DATE,
  LEGAL_VERSION,
  USER_AGREEMENT
} from '@/content/legal'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  initialTab: { type: String, default: 'agreement' },
  // 登录后的协议入口：仅可阅读/同意，不提供“不同意”选项
  postLogin: { type: Boolean, default: false }
})
const emit = defineEmits(['update:modelValue', 'accept'])

const currentTab = ref(USER_AGREEMENT.key)
const document = computed(() => LEGAL_DOCUMENTS[currentTab.value] || USER_AGREEMENT)

function syncTab(tab) {
  currentTab.value = tab === DATA_STORAGE_TERMS.key ? DATA_STORAGE_TERMS.key : USER_AGREEMENT.key
}

watch(
  () => props.initialTab,
  (tab) => syncTab(tab),
  { immediate: true }
)
watch(
  () => props.modelValue,
  (visible) => {
    if (visible) syncTab(props.initialTab)
  },
  { immediate: true }
)

function close() {
  emit('update:modelValue', false)
}

function accept() {
  emit('accept')
  emit('update:modelValue', false)
}
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    width="min(760px, 92vw)"
    top="6vh"
    append-to-body
    class="legal-dialog"
    :close-on-click-modal="true"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template #header>
      <div class="legal-dialog-head">
        <div class="legal-dialog-eyebrow">{{ postLogin ? '协议与条款' : '登录前请阅读' }}</div>
        <h2>用户协议与数据存储条款</h2>
        <p>版本 {{ LEGAL_VERSION }} · 生效日期 {{ LEGAL_EFFECTIVE_DATE }}</p>
      </div>
    </template>

    <div class="legal-tabs" role="tablist" aria-label="协议与条款">
      <button
        v-for="tab in [USER_AGREEMENT, DATA_STORAGE_TERMS]"
        :key="tab.key"
        type="button"
        role="tab"
        :aria-selected="currentTab === tab.key"
        class="legal-tab"
        :class="{ active: currentTab === tab.key }"
        @click="syncTab(tab.key)"
      >
        {{ tab.title }}
      </button>
    </div>

    <div class="legal-scroll" tabindex="0">
      <article class="legal-document">
        <h3>{{ document.title }}</h3>
        <p class="legal-summary">{{ document.summary }}</p>
        <section v-for="section in document.sections" :key="section.title">
          <h4>{{ section.title }}</h4>
          <p v-for="(paragraph, index) in section.paragraphs || []" :key="`p-${index}`">
            {{ paragraph }}
          </p>
          <ul v-if="section.items?.length">
            <li v-for="(item, index) in section.items" :key="`i-${index}`">{{ item }}</li>
          </ul>
        </section>
        <div v-if="document.key === DATA_STORAGE_TERMS.key" class="legal-note">
          特别提示：开发阶段为优化用户体验，服务器可能会对未见过的题目数据结构进行存档，以便于后续进行针对性优化。具体范围、目的和删除方式见上文第二节、第五节。
        </div>
      </article>
    </div>

    <template #footer>
      <div class="legal-dialog-footer">
        <span v-if="postLogin">登录后视为你已同意《用户协议》与《数据存储条款》，可随时在此查阅。</span>
        <span v-else>请完整阅读后确认；你也可以在登录页单独勾选同意。</span>
        <div class="legal-dialog-actions">
          <el-button v-if="!postLogin" @click="close">暂不同意</el-button>
          <el-button type="primary" @click="accept">我已阅读并同意</el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.legal-dialog-head {
  padding-right: 28px;
}
.legal-dialog-eyebrow {
  margin-bottom: 6px;
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.12em;
  color: var(--el-color-primary);
}
.legal-dialog-head h2 {
  margin: 0;
  font-size: 21px;
  line-height: 1.4;
  color: var(--el-text-color-primary);
}
.legal-dialog-head p {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.legal-tabs {
  display: flex;
  gap: 8px;
  margin-bottom: 14px;
  padding: 4px;
  border-radius: 10px;
  background: var(--el-fill-color-lighter);
}
.legal-tab {
  flex: 1;
  padding: 8px 12px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--el-text-color-secondary);
  font-size: 13px;
  font-family: inherit;
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
}
.legal-tab:hover {
  color: var(--el-color-primary);
}
.legal-tab.active {
  background: var(--el-bg-color);
  color: var(--el-color-primary);
  font-weight: 600;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.08);
}
.legal-scroll {
  max-height: 58vh;
  overflow-y: auto;
  padding: 2px 14px 4px 2px;
  border-radius: 8px;
  scrollbar-gutter: stable;
}
.legal-document {
  padding: 18px 20px 20px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  background: var(--el-fill-color-lighter);
  color: var(--el-text-color-regular);
  font-size: 13px;
  line-height: 1.85;
}
.legal-document h3 {
  margin: 0 0 10px;
  font-size: 17px;
  color: var(--el-text-color-primary);
}
.legal-document .legal-summary {
  margin: 0 0 16px;
  padding: 10px 12px;
  border-left: 3px solid var(--el-color-primary);
  border-radius: 0 8px 8px 0;
  background: rgba(99, 102, 241, 0.08);
  color: var(--el-text-color-primary);
}
.legal-document section {
  margin-top: 15px;
}
.legal-document h4 {
  margin: 0 0 6px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.legal-document p {
  margin: 0 0 7px;
}
.legal-document ul {
  margin: 0;
  padding-left: 19px;
}
.legal-document li {
  margin: 4px 0;
}
.legal-note {
  margin-top: 18px;
  padding: 10px 12px;
  border: 1px solid var(--el-color-warning-light-5);
  border-radius: 8px;
  background: var(--el-color-warning-light-9);
  color: var(--el-text-color-primary);
  font-size: 12.5px;
  line-height: 1.75;
}
.legal-dialog-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
}
.legal-dialog-footer > span {
  font-size: 12px;
  line-height: 1.55;
  color: var(--el-text-color-secondary);
  text-align: left;
}
.legal-dialog-actions {
  display: flex;
  gap: 8px;
  margin-left: auto;
}
@media (max-width: 640px) {
  .legal-dialog-head { padding-right: 24px; }
  .legal-dialog-eyebrow { margin-bottom: 3px; font-size: 10.5px; }
  .legal-dialog-head h2 { font-size: 17.5px; }
  .legal-dialog-head p { margin-top: 3px; font-size: 10.5px; }
  .legal-tabs { margin-bottom: 10px; gap: 4px; }
  .legal-tab { padding: 8px 6px; font-size: 12.5px; }
  .legal-scroll {
    flex: 1;
    min-height: 0;
    max-height: none;
    padding: 0 2px 4px 0;
    scrollbar-gutter: auto;
  }
  .legal-document {
    padding: 12px 12px 14px;
    font-size: 12.5px;
    line-height: 1.75;
  }
  .legal-document h3 { margin-bottom: 8px; font-size: 16px; }
  .legal-document .legal-summary { margin-bottom: 12px; padding: 8px 10px; }
  .legal-document section { margin-top: 12px; }
  .legal-document h4 { margin-bottom: 4px; font-size: 13px; }
  .legal-document ul { padding-left: 17px; }
  .legal-note { margin-top: 12px; padding: 8px 10px; font-size: 12px; }
  .legal-dialog-footer { gap: 0; }
  .legal-dialog-footer > span { display: none; }
  .legal-dialog-actions { width: 100%; margin-left: 0; }
  .legal-dialog-actions .el-button { flex: 1; margin-left: 0; }
}
</style>
