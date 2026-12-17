<script setup>
import { reactive, ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import {
  getStudentProfile,
  updateStudentProfile,
  generateStudentPrompt,
  syncStudentFromChaoxing
} from '@/api/student'

const fields = [
  'name',
  'student_id',
  'uid',
  'school',
  'major',
  'class_name',
  'gender',
  'hometown',
  'hobbies',
  'personality',
  'writing_style',
  'course_experience',
  'growth_experience',
  'strengths',
  'weaknesses',
  'goals',
  'extra_info',
  'prompt'
]

const form = reactive(Object.fromEntries(fields.map((f) => [f, ''])))
const loading = ref(false)
const saving = ref(false)
const generating = ref(false)
const syncing = ref(false)
const updatedAt = ref('')
const answerDetail = ref(2)

const answerDetailMarks = {
  1: '很精简',
  2: '较精简',
  3: '适中',
  4: '较详细',
  5: '很详细'
}

function normalizeAnswerDetail(value) {
  const n = Number(value)
  if (!Number.isFinite(n)) return 2
  return Math.min(5, Math.max(1, Math.round(n)))
}

function answerDetailLabel() {
  return answerDetailMarks[normalizeAnswerDetail(answerDetail.value)]
}

function answerDetailHint() {
  return {
    1: '只保留最核心的要点，尽量用 1～2 句话，不展开、不举例。',
    2: '答案长度不长但基本合理：2～4 句话或一个简短段落覆盖主要要点，不写冗长背景或长篇分点。',
    3: '给出中等详略的完整答案：把关键要点说明白，适度展开原因或依据。',
    4: '在主要要点之外适当补充原因、例子或推导，层次清晰，较完整。',
    5: '逐点展开论述，补充依据、例子与必要的推导，内容充分、逻辑严密。'
  }[normalizeAnswerDetail(answerDetail.value)]
}

function applyProfile(data) {
  for (const f of fields) form[f] = data?.[f] || ''
  answerDetail.value = normalizeAnswerDetail(data?.answer_detail)
  updatedAt.value = data?.updated_at || ''
}

async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    applyProfile(await getStudentProfile({ silentError: silent }))
  } catch (e) {
    /* 请求层已统一提示 */
  } finally {
    if (!silent) loading.value = false
  }
}

function payload() {
  return {
    ...Object.fromEntries(fields.map((f) => [f, form[f] || ''])),
    answer_detail: normalizeAnswerDetail(answerDetail.value)
  }
}

async function saveProfile(showMessage = true) {
  saving.value = true
  try {
    const data = await updateStudentProfile(payload())
    applyProfile(data)
    if (showMessage) ElMessage.success('已保存模拟个人档案')
    return data
  } catch (e) {
    // 保存失败返回 null，由调用方中止后续动作；提示由请求层统一处理
    return null
  } finally {
    saving.value = false
  }
}

async function onGeneratePrompt() {
  generating.value = true
  try {
    // 先保存最新录入内容，再让 AI 根据档案生成提示词
    const saved = await saveProfile(false)
    if (!saved) return
    const data = await generateStudentPrompt()
    applyProfile(data)
    ElMessage.success('已生成模拟个人提示词')
  } catch (e) {
    /* 请求层已统一提示 */
  } finally {
    generating.value = false
  }
}

async function onSync() {
  syncing.value = true
  try {
    const data = await syncStudentFromChaoxing()
    applyProfile(data)
    ElMessage.success('已从学习通同步个人信息')
  } catch (e) {
    /* 请求层已统一提示 */
  } finally {
    syncing.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page-shell">
    <div class="page-hero">
      <div>
        <div class="page-eyebrow">Persona</div>
        <h2 class="page-hero-title">模拟个人</h2>
        <div class="page-hero-sub">
          录入真实信息 → 生成 AI 提示词 → AI 以「你本人」的口吻作答；个人档案也会作为工具供 AI 读取。
        </div>
      </div>
    </div>

    <section class="surface-card">
      <div class="section-head">
        <div class="section-head-left">
          <div class="section-icon"><el-icon><User /></el-icon></div>
          <div>
            <div class="section-title">基本信息</div>
            <div class="section-sub">姓名、学号、学校与专业等基础身份信息</div>
          </div>
        </div>
        <el-button
          type="primary"
          plain
          size="small"
          :loading="syncing"
          @click="onSync"
        >
          从学习通同步
        </el-button>
      </div>
      <div class="surface-body">
        <el-row :gutter="16">
          <el-col :xs="24" :sm="12" :md="8">
            <el-form-item label="姓名">
              <el-input v-model="form.name" placeholder="例如：张三" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12" :md="8">
            <el-form-item label="学号">
              <el-input v-model="form.student_id" placeholder="例如：202600010001" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12" :md="8">
            <el-form-item label="学校">
              <el-input v-model="form.school" placeholder="例如：某某大学" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12" :md="8">
            <el-form-item label="专业">
              <el-input v-model="form.major" placeholder="例如：计算机科学与技术" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12" :md="8">
            <el-form-item label="班级">
              <el-input v-model="form.class_name" placeholder="例如：2026 级 1 班" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12" :md="8">
            <el-form-item label="性别">
              <el-input v-model="form.gender" placeholder="选填" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12" :md="8">
            <el-form-item label="家乡">
              <el-input v-model="form.hometown" placeholder="选填，例如：某省某市" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12" :md="8">
            <el-form-item label="学习通 UID">
              <el-input v-model="form.uid" placeholder="同步后自动填充" />
            </el-form-item>
          </el-col>
        </el-row>
      </div>
    </section>

    <section class="surface-card">
      <div class="section-head">
        <div class="section-head-left">
          <div class="section-icon"><el-icon><EditPen /></el-icon></div>
          <div>
            <div class="section-title">性格、表达与真实经历</div>
            <div class="section-sub">细节越真实，AI 越像本人；这些信息用于生成更贴近你的作答内容</div>
          </div>
        </div>
      </div>
      <div class="surface-body">
        <el-row :gutter="16">
          <el-col :xs="24" :md="12">
            <el-form-item label="性格特点">
              <el-input
                v-model="form.personality"
                type="textarea"
                :rows="3"
                placeholder="例如：慢热但熟了之后话多；习惯先观察再表达；遇到困难会先自己扛一段时间……"
              />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="12">
            <el-form-item label="写作风格">
              <el-input
                v-model="form.writing_style"
                type="textarea"
                :rows="3"
                placeholder="例如：口语化、句子偏短、喜欢用具体的校园生活例子，不喜欢堆砌排比和口号……"
              />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="12">
            <el-form-item label="兴趣爱好">
              <el-input
                v-model="form.hobbies"
                type="textarea"
                :rows="2"
                placeholder="例如：运动、阅读、摄影……"
              />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="12">
            <el-form-item label="优点与擅长">
              <el-input
                v-model="form.strengths"
                type="textarea"
                :rows="2"
                placeholder="例如：执行力强、细心、愿意帮助同学……"
              />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="12">
            <el-form-item label="不足与困惑">
              <el-input
                v-model="form.weaknesses"
                type="textarea"
                :rows="2"
                placeholder="例如：容易焦虑、拖延、在人多的时候不敢发言……"
              />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="12">
            <el-form-item label="目标与规划">
              <el-input
                v-model="form.goals"
                type="textarea"
                :rows="2"
                placeholder="例如：打好专业基础、准备考研/就业、希望变得更自信……"
              />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="12">
            <el-form-item label="课程学习经历 / 感受">
              <el-input
                v-model="form.course_experience"
                type="textarea"
                :rows="3"
                placeholder="例如：这门课哪次作业/哪个活动让你印象深；真实的困惑和收获……"
              />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="12">
            <el-form-item label="成长经历与重要事件">
              <el-input
                v-model="form.growth_experience"
                type="textarea"
                :rows="3"
                placeholder="例如：一次转专业、一次比赛、一次失败或一段关系中的成长……（可写进报告的素材）"
              />
            </el-form-item>
          </el-col>
          <el-col :xs="24">
            <el-form-item label="其他补充">
              <el-input
                v-model="form.extra_info"
                type="textarea"
                :rows="3"
                placeholder="其他想让 AI 知道的个人特点、口头禅、偏好或需要避免的内容……"
              />
            </el-form-item>
          </el-col>
        </el-row>
      </div>
    </section>

    <section class="surface-card answer-detail-card">
      <div class="section-head">
        <div class="section-head-left">
          <div class="section-icon"><el-icon><EditPen /></el-icon></div>
          <div>
            <div class="section-title">答案详细度</div>
            <div class="section-sub">
              AI 以你本人身份回答简答题等主观题时的篇幅；题目或模板明确要求字数时优先遵守题目要求
            </div>
          </div>
        </div>
        <el-tag type="primary" effect="plain" round>{{ answerDetailLabel() }}</el-tag>
      </div>
      <div class="surface-body">
        <div class="answer-detail-slider">
          <el-slider
            v-model="answerDetail"
            :min="1"
            :max="5"
            :step="1"
            :marks="answerDetailMarks"
            :show-tooltip="false"
            show-stops
          />
        </div>
        <div class="answer-detail-hint">
          <strong>当前「{{ answerDetailLabel() }}」：</strong>{{ answerDetailHint() }}
        </div>
      </div>
    </section>

    <section class="surface-card">
      <div class="section-head">
        <div class="section-head-left">
          <div class="section-icon"><el-icon><MagicStick /></el-icon></div>
          <div>
            <div class="section-title">AI 人格提示词</div>
            <div class="section-sub">
              每次作答会自动注入该提示词；AI 也可通过 get_student_profile 工具读取个人档案
            </div>
          </div>
        </div>
      </div>
      <div class="surface-body">
        <el-input
          v-model="form.prompt"
          class="prompt-input"
          type="textarea"
          :rows="12"
          placeholder="点击下方「AI 生成提示词」，或手动编写用于模拟你本人的提示词……"
        />
        <div class="actions">
          <el-button
            type="primary"
            :loading="generating"
            :disabled="saving || syncing"
            @click="onGeneratePrompt"
          >
            AI 生成提示词
          </el-button>
          <el-button
            type="success"
            :loading="saving"
            :disabled="generating || syncing"
            @click="saveProfile(true)"
          >
            保存档案
          </el-button>
          <span v-if="updatedAt" class="updated-at">
            <el-icon><Clock /></el-icon>
            最近更新：{{ new Date(updatedAt).toLocaleString() }}
          </span>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 16px 20px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.section-head-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.section-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  flex-shrink: 0;
  border-radius: 10px;
  color: var(--brand-primary);
  background: var(--el-color-primary-light-9);
  font-size: 18px;
}
.section-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.section-sub {
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.55;
  color: var(--el-text-color-secondary);
}
:deep(.el-form-item) {
  margin-bottom: 16px;
}
:deep(.el-form-item__label) {
  font-weight: 500;
  color: var(--el-text-color-regular);
}
.prompt-input :deep(.el-textarea__inner) {
  font-size: 13.5px;
  line-height: 1.85;
  padding: 12px 14px;
}
.actions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 16px;
  flex-wrap: wrap;
}
.updated-at {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-left: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.answer-detail-card .section-head {
  flex-wrap: wrap;
}
.answer-detail-slider {
  padding: 6px 14px 34px;
}
.answer-detail-slider :deep(.el-slider__marks-text) {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}
.answer-detail-hint {
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--el-fill-color-lighter);
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}
.answer-detail-hint strong {
  color: var(--el-text-color-primary);
}
@media (max-width: 600px) {
  .section-head {
    flex-wrap: wrap;
  }
}
</style>
