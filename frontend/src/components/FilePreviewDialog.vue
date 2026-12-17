<script setup>
import { ref, watch, onBeforeUnmount } from 'vue'
import { ElMessage } from 'element-plus'
import { getErrorMessage } from '@/utils/error'
import {
  getSubmissionFilePreview,
  downloadSubmissionFile
} from '@/api/report'
import {
  getAssignmentTemplatePreview,
  downloadAssignmentTemplate,
  getAttachmentPreview,
  downloadAttachment
} from '@/api/assignment'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  reportId: { type: String, default: '' },
  assignmentId: { type: String, default: '' },
  objectId: { type: String, default: '' },
  sourceType: { type: String, default: 'submission' }, // submission | template | attachment
  file: { type: Object, default: null },
  index: { type: Number, default: 0 }
})
const emit = defineEmits(['update:modelValue'])

const loading = ref(false)
const error = ref('')
const previewKind = ref('') // pdf | image
const previewUrl = ref('')

// 除图片外，所有文档文件都由后端统一转成 PDF 后用同一个 PDF 阅读器预览
const DOCUMENT_FORMATS = ['pdf', 'docx', 'txt', 'md', 'markdown', 'csv', 'json', 'html', 'htm', 'xlsx', 'pptx']
const IMAGE_FORMATS = ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp']

function extOf(file) {
  const name = (file?.filename || file?.name || file?.path || '').toString()
  const idx = name.lastIndexOf('.')
  return idx >= 0 ? name.slice(idx + 1).toLowerCase() : ''
}

function fileFormat(file) {
  return (
    String(file?.format || file?.filetype || '').replace(/^\./, '').toLowerCase() ||
    extOf(file)
  )
}

function cleanup() {
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  previewUrl.value = ''
  previewKind.value = ''
  error.value = ''
  loading.value = false
}

async function loadPreview() {
  cleanup()
  const isTemplate = props.sourceType === 'template'
  const isAttachment = props.sourceType === 'attachment'
  if (
    !props.file ||
    (isTemplate ? !props.assignmentId : isAttachment ? !props.objectId : !props.reportId)
  ) {
    error.value = '缺少文件预览信息'
    return
  }
  const fetchPreview = (responseType) => {
    if (isTemplate) {
      return getAssignmentTemplatePreview(props.assignmentId, props.file.template_id, responseType)
    }
    if (isAttachment) {
      return getAttachmentPreview(
        props.objectId,
        props.file.name || props.file.filename || ''
      )
    }
    return getSubmissionFilePreview(props.reportId, props.index, responseType)
  }
  const fmt = fileFormat(props.file)
  const ext = extOf(props.file)
  loading.value = true
  try {
    if (IMAGE_FORMATS.includes(fmt) || IMAGE_FORMATS.includes(ext)) {
      const blob = await fetchPreview('blob')
      const imgBlob = blob instanceof Blob ? blob : new Blob([blob])
      previewUrl.value = URL.createObjectURL(imgBlob)
      previewKind.value = 'image'
    } else if (DOCUMENT_FORMATS.includes(fmt) || DOCUMENT_FORMATS.includes(ext)) {
      const blob = await fetchPreview('blob')
      const pdfBlob = blob instanceof Blob
        ? new Blob([blob], { type: 'application/pdf' })
        : new Blob([blob], { type: 'application/pdf' })
      previewUrl.value = URL.createObjectURL(pdfBlob)
      previewKind.value = 'pdf'
    } else {
      error.value = '该文件格式暂不支持在线预览，请下载后查看'
    }
  } catch (e) {
    error.value = getErrorMessage(e, '预览加载失败，请重试或下载原文件查看')
  } finally {
    loading.value = false
  }
}

async function downloadOriginal() {
  if (!props.file) return
  try {
    const blob =
      props.sourceType === 'template'
        ? await downloadAssignmentTemplate(props.assignmentId, props.file.template_id)
        : props.sourceType === 'attachment'
          ? await downloadAttachment(props.objectId)
          : await downloadSubmissionFile(props.reportId, props.index)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download =
      props.file.filename || props.file.name || `提交文件-${props.index + 1}`
    a.click()
    URL.revokeObjectURL(url)
    ElMessage.success(
      `已下载 ${props.file.filename || props.file.name || '提交文件'}`
    )
  } catch (e) {
    /* 错误已统一处理 */
  }
}

watch(
  () => [
    props.modelValue,
    props.file?.path,
    props.file?.template_id,
    props.file?.filename,
    props.file?.name,
    props.index,
    props.reportId,
    props.assignmentId,
    props.objectId,
    props.sourceType
  ],
  ([open]) => {
    if (open) loadPreview()
    else cleanup()
  }
)

onBeforeUnmount(cleanup)
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    :title="`在线预览：${file?.filename || file?.name || ''}`"
    width="1120px"
    top="5vh"
    align-center
      :close-on-click-modal="true"
    destroy-on-close
    @update:model-value="emit('update:modelValue', $event)"
    @closed="cleanup"
  >
    <div v-loading="loading" class="file-preview-body">
      <el-empty v-if="error" :description="error" :image-size="80" />
      <template v-else-if="previewKind === 'pdf'">
        <iframe
          v-if="previewUrl"
          :src="previewUrl"
          class="preview-frame"
          title="PDF 在线预览"
        ></iframe>
      </template>
      <template v-else-if="previewKind === 'image'">
        <div class="image-wrap">
          <img v-if="previewUrl" :src="previewUrl" class="preview-image" alt="图片预览" />
        </div>
      </template>
      <el-empty v-else-if="!loading" description="正在准备预览…" :image-size="60" />
    </div>
    <template #footer>
      <div class="dialog-footer">
        <el-button class="dialog-close-btn" @click="emit('update:modelValue', false)">关闭</el-button>
        <div class="dialog-footer-actions">
          <el-button v-if="file" type="primary" @click="downloadOriginal">下载原文件</el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.dialog-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  width: 100%;
}
.dialog-footer-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  flex-wrap: wrap;
  margin-left: auto;
}
.dialog-footer .el-button {
  margin-left: 0;
}
.file-preview-body {
  height: 72vh;
  min-height: 420px;
  display: flex;
  flex-direction: column;
  background: var(--el-fill-color-light);
  border-radius: 8px;
  overflow: hidden;
}
.preview-frame {
  width: 100%;
  height: 100%;
  flex: 1;
  border: none;
  background: #fff;
}
.image-wrap {
  flex: 1;
  overflow: auto;
  display: flex;
  justify-content: center;
  align-items: flex-start;
  padding: 12px;
  background: #fff;
}
.preview-image {
  max-width: 100%;
  height: auto;
  display: block;
}
</style>
