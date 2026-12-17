<script setup>
import { reactive, ref, computed, nextTick, onBeforeUnmount, onMounted } from 'vue'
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
const detailExampleAnswerRef = ref(null)

const answerDetailMarks = {
  1: '很精简',
  2: '较精简',
  3: '适中',
  4: '较详细',
  5: '很详细'
}

const detailOptions = [
  { value: 1, label: '很精简' },
  { value: 2, label: '较精简' },
  { value: 3, label: '适中' },
  { value: 4, label: '较详细' },
  { value: 5, label: '很详细' }
]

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
    3: '给出中等详略的完整答案：把关键要点说明明白，适度展开原因或依据。',
    4: '在主要要点之外适当补充原因、例子或推导，层次清晰，较完整。',
    5: '逐点展开论述，补充依据、例子与必要的推导，内容充分、逻辑严密。'
  }[normalizeAnswerDetail(answerDetail.value)]
}

function answerDetailExample() {
  return {
    1: '印象最深的是大一的高数课，它让我学会了主动思考和及时复盘。',
    2: '印象最深的是大一的高数课。老师习惯先讲思路再推导公式，我慢慢养成课前预习、课后整理错题的习惯，期末成绩提高了不少。',
    3: '印象最深的是大一的高数课。刚开学时我习惯照抄板书、考前刷题，但第一次月考并不理想。后来我开始课前预习，课后按题型整理错题，也常和同学讨论，逐渐跟上了课堂节奏，期末成绩明显提升，也让我更重视主动思考和及时复盘。',
    4: '印象最深的是大一的高数课。刚开学时我习惯照抄板书、考前刷题，但第一次月考成绩并不理想。后来我试着课前预习，把没看懂的地方标出来；上课重点听这些内容；课后按题型整理错题，写清错误原因和正确思路。遇到卡住的问题，我会先自己推导，再和室友讨论或请教老师。坚持半个学期后，我逐渐跟上了课堂节奏，期末成绩也比第一次月考提高了不少。这让我明白，大学学习更需要主动思考和及时复盘。',
    5: '印象最深的是大一上学期的高数课。刚入学时我仍沿用高中的学习方式：上课忙着抄板书，课后靠刷题，不会的题就跳过，结果第一次月考成绩并不理想，一度有些焦虑。后来我注意到老师讲新内容时总会先解释思路，再逐步推导公式，于是尝试改变：课前花二十分钟预习，把看不懂的定义和例题做上标记；上课重点听自己标记的地方；课后按章节整理错题，写清错误原因和正确思路；遇到反复卡住的问题，先自己完整推导一遍，再和室友讨论或去办公室请教老师。这样坚持了半个学期，我逐渐能跟上课堂节奏，期末成绩比第一次月考提高了不少。更重要的是，我学会了先理解再记忆、遇到问题及时复盘，这为后续学习专业课打下了基础。'
  }[normalizeAnswerDetail(answerDetail.value)] || ''
}

let detailScrollRaf = 0

function scrollToBottomSmoothly(scroller, duration = 460) {
  if (!scroller) return
  const target = Math.max(0, scroller.scrollHeight - scroller.clientHeight)
  const start = scroller.scrollTop
  if (target - start < 2) return
  const reduceMotion =
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  if (reduceMotion) {
    scroller.scrollTop = target
    return
  }
  if (detailScrollRaf) cancelAnimationFrame(detailScrollRaf)
  const startTime = performance.now()
  const step = (now) => {
    const progress = Math.min(1, (now - startTime) / duration)
    const eased =
      progress < 0.5
        ? 4 * progress * progress * progress
        : 1 - Math.pow(-2 * progress + 2, 3) / 2
    scroller.scrollTop = start + (target - start) * eased
    if (progress < 1) {
      detailScrollRaf = requestAnimationFrame(step)
    } else {
      detailScrollRaf = 0
    }
  }
  detailScrollRaf = requestAnimationFrame(step)
}

async function selectAnswerDetail(value) {
  answerDetail.value = value
  await nextTick()
  if (detailExampleAnswerRef.value) detailExampleAnswerRef.value.scrollTop = 0
  // 较详细 / 很详细会展开较长示例，等待布局更新后平滑滚到底部
  if (value < 4) return
  await new Promise((resolve) => {
    requestAnimationFrame(() => requestAnimationFrame(resolve))
  })
  const main = document.querySelector('.main')
  if (main && main.scrollHeight > main.clientHeight) {
    scrollToBottomSmoothly(main)
    return
  }
  if (typeof window !== 'undefined') {
    scrollToBottomSmoothly(document.scrollingElement || document.documentElement)
  }
}

const displayName = computed(() => String(form.name || '').trim() || '未填写姓名')
const avatarInitial = computed(() => String(form.name || '').trim().slice(0, 1) || '我')
const promptLength = computed(() => String(form.prompt || '').length)

const profileCompletion = computed(() => {
  const tracked = fields.filter((f) => !['uid', 'prompt'].includes(f))
  const filled = tracked.filter((f) => String(form[f] || '').trim()).length
  const total = tracked.length
  return {
    filled,
    total,
    percent: total ? Math.round((filled / total) * 100) : 0
  }
})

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

onBeforeUnmount(() => {
  if (detailScrollRaf) cancelAnimationFrame(detailScrollRaf)
  detailScrollRaf = 0
})
</script>

<template>
  <div class="page-shell student-page">
    <div class="page-hero">
      <div>
        <div class="page-eyebrow">Persona</div>
        <h2 class="page-hero-title">模拟个人</h2>
        <div class="page-hero-sub">
          录入真实的个人档案与表达习惯，生成 AI 人格提示词，让每次作答都更像「你本人」。
        </div>
      </div>
    </div>

    <section class="profile-hero">
      <div class="profile-avatar">{{ avatarInitial }}</div>
      <div class="profile-main">
        <div class="profile-title-row">
          <h3 class="profile-name">{{ displayName }}</h3>
          <el-tag v-if="form.student_id" size="small" effect="plain" round>学号 {{ form.student_id }}</el-tag>
          <el-tag v-if="updatedAt" size="small" type="success" effect="plain" round>档案已保存</el-tag>
        </div>
        <div class="profile-meta">
          <span>{{ form.school || '未填写学校' }}</span>
          <span>{{ form.major || '未填写专业' }}</span>
          <span v-if="form.class_name">{{ form.class_name }}</span>
          <span v-if="form.gender">{{ form.gender }}</span>
          <span v-if="form.hometown">{{ form.hometown }}</span>
        </div>
        <div class="profile-style-line">
          <el-icon><EditPen /></el-icon>
          <span>当前答案详细度：{{ answerDetailLabel() }}</span>
          <span class="style-dot">·</span>
          <span>AI 会结合你的档案与提示词进行作答</span>
        </div>
      </div>
      <div class="profile-side">
        <div class="completion-head">
          <span>档案完整度</span>
          <strong>{{ profileCompletion.percent }}%</strong>
        </div>
        <div class="completion-bar">
          <div class="completion-fill" :style="{ width: profileCompletion.percent + '%' }"></div>
        </div>
        <div class="completion-sub">
          已填写 {{ profileCompletion.filled }} / {{ profileCompletion.total }} 项基础档案
        </div>
      </div>
    </section>

    <section class="surface-card">
      <div class="section-head">
        <div class="section-head-left">
          <div class="section-icon"><el-icon><User /></el-icon></div>
          <div>
            <div class="section-title">基本信息</div>
            <div class="section-sub">姓名、学号、学校与专业等基础身份信息，用于确认身份与报告署名</div>
          </div>
        </div>
        <el-button
          type="primary"
          plain
          :loading="syncing"
          @click="onSync"
        >
          <el-icon v-if="!syncing"><Refresh /></el-icon>
          从学习通同步
        </el-button>
      </div>
      <div class="surface-body">
        <el-form :model="form" label-position="top" class="profile-form">
          <div class="form-section-label">
            <span>身份资料</span>
            <small>尽量与学习通保持一致，方便报告与文件自动使用</small>
          </div>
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
        </el-form>
      </div>
    </section>

    <section class="surface-card">
      <div class="section-head">
        <div class="section-head-left">
          <div class="section-icon"><el-icon><EditPen /></el-icon></div>
          <div>
            <div class="section-title">性格、表达与真实经历</div>
            <div class="section-sub">细节越真实，AI 越像本人；这些信息会用于生成更贴近你的作答内容</div>
          </div>
        </div>
        <el-tag size="small" type="info" effect="plain" round>可选补充</el-tag>
      </div>
      <div class="surface-body">
        <el-form :model="form" label-position="top" class="profile-form">
          <div class="form-section-label">
            <span>性格与表达</span>
            <small>告诉 AI 你的思考方式、表达习惯与关注点</small>
          </div>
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
          </el-row>

          <div class="form-divider"></div>

          <div class="form-section-label">
            <span>经历与补充</span>
            <small>真实的课程体验与成长故事，会让回答更有个人色彩</small>
          </div>
          <el-row :gutter="16">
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
                  :rows="2"
                  placeholder="其他想让 AI 知道的个人特点、口头禅、偏好或需要避免的内容……"
                />
              </el-form-item>
            </el-col>
          </el-row>
        </el-form>
      </div>
    </section>

    <div class="lower-grid">
      <section class="surface-card answer-detail-card">
        <div class="section-head">
          <div class="section-head-left">
            <div class="section-icon"><el-icon><EditPen /></el-icon></div>
            <div>
              <div class="section-title">答案详细度</div>
              <div class="section-sub">
                AI 以你本人身份回答简答题等主观题时的篇幅
              </div>
            </div>
          </div>
          <el-tag type="primary" effect="plain" round>{{ answerDetailLabel() }}</el-tag>
        </div>
        <div class="surface-body detail-body">
          <div class="detail-levels" role="radiogroup" aria-label="答案详细度">
            <button
              v-for="opt in detailOptions"
              :key="opt.value"
              type="button"
              role="radio"
              :aria-checked="normalizeAnswerDetail(answerDetail) === opt.value"
              class="detail-level"
              :class="{ active: normalizeAnswerDetail(answerDetail) === opt.value }"
              @click="selectAnswerDetail(opt.value)"
            >
              <span class="detail-level-bars" aria-hidden="true">
                <i v-for="n in 5" :key="n" :class="{ on: n <= opt.value }"></i>
              </span>
              <span class="detail-level-label">{{ opt.label }}</span>
            </button>
          </div>
          <div class="detail-hint">
            <div class="detail-hint-title">
              <el-icon><InfoFilled /></el-icon>
              当前「{{ answerDetailLabel() }}」
            </div>
            <div class="detail-hint-text">{{ answerDetailHint() }}</div>
          </div>
          <div class="detail-example">
            <div class="detail-example-top">
              <span class="detail-example-tag">示例回答</span>
              <span class="detail-example-question">
                题目：请谈谈你大学期间印象最深的一次课程学习经历。
              </span>
            </div>
            <div ref="detailExampleAnswerRef" class="detail-example-answer">
              <span class="detail-example-prefix">答：</span>{{ answerDetailExample() }}
            </div>
          </div>
          <div class="detail-footnote">
            <el-icon><InfoFilled /></el-icon>
            题目或模板明确要求字数时，优先遵守题目要求
          </div>
        </div>
      </section>

      <section class="surface-card prompt-card">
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
          <span class="prompt-count">{{ promptLength }} 字</span>
        </div>
        <div class="surface-body prompt-body">
          <el-input
            v-model="form.prompt"
            class="prompt-input"
            type="textarea"
            :rows="9"
            resize="vertical"
            placeholder="点击下方「AI 生成提示词」，或手动编写用于模拟你本人的提示词……"
          />
          <div class="prompt-actions">
            <div class="prompt-action-buttons">
              <el-button
                type="primary"
                :loading="generating"
                :disabled="saving || syncing"
                @click="onGeneratePrompt"
              >
                <el-icon v-if="!generating"><MagicStick /></el-icon>
                AI 生成提示词
              </el-button>
              <el-button
                type="success"
                :loading="saving"
                :disabled="generating || syncing"
                @click="saveProfile(true)"
              >
                <el-icon v-if="!saving"><Check /></el-icon>
                保存档案
              </el-button>
            </div>
            <span v-if="updatedAt" class="updated-at">
              <el-icon><Clock /></el-icon>
              最近更新：{{ new Date(updatedAt).toLocaleString() }}
            </span>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.student-page {
  gap: 18px;
}

/* ---- 档案概览 ---- */
.profile-hero {
  position: relative;
  display: flex;
  align-items: center;
  gap: 18px;
  padding: 20px 22px;
  border-radius: var(--app-card-radius);
  border: 1px solid var(--app-border);
  background: linear-gradient(120deg, rgba(99, 102, 241, 0.13), rgba(139, 92, 246, 0.05) 45%, rgba(20, 184, 166, 0.06));
  box-shadow: var(--app-card-shadow);
  overflow: hidden;
}
.profile-hero::after {
  content: '';
  position: absolute;
  right: -40px;
  top: -80px;
  width: 220px;
  height: 220px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(139, 92, 246, 0.16), transparent 68%);
  pointer-events: none;
}
.profile-avatar {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 60px;
  height: 60px;
  flex-shrink: 0;
  border-radius: 18px;
  color: #fff;
  font-size: 25px;
  font-weight: 800;
  letter-spacing: 0;
  background: linear-gradient(135deg, #6366f1, #8b5cf6 55%, #ec4899);
  box-shadow: 0 10px 22px rgba(99, 102, 241, 0.28);
}
.profile-main {
  position: relative;
  z-index: 1;
  min-width: 0;
  flex: 1;
}
.profile-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.profile-name {
  margin: 0;
  font-size: 19px;
  font-weight: 700;
  line-height: 1.4;
  color: var(--el-text-color-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}
.profile-meta {
  display: flex;
  align-items: center;
  gap: 6px 14px;
  flex-wrap: wrap;
  margin-top: 7px;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}
.profile-meta span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.profile-meta span::before {
  content: '';
  width: 4px;
  height: 4px;
  flex-shrink: 0;
  border-radius: 50%;
  background: var(--el-color-primary);
  opacity: 0.65;
}
.profile-style-line {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 8px;
  font-size: 12px;
  line-height: 1.55;
  color: var(--el-text-color-secondary);
}
.profile-style-line .el-icon {
  color: var(--brand-primary);
  font-size: 13px;
}
.style-dot {
  opacity: 0.5;
}
.profile-side {
  position: relative;
  z-index: 1;
  width: 250px;
  flex-shrink: 0;
  padding-left: 20px;
  border-left: 1px solid var(--el-border-color-lighter);
}
.completion-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.completion-head strong {
  font-size: 22px;
  font-weight: 800;
  line-height: 1;
  color: var(--brand-primary);
  font-variant-numeric: tabular-nums;
}
.completion-bar {
  height: 7px;
  margin-top: 10px;
  border-radius: 999px;
  background: var(--el-fill-color-dark);
  overflow: hidden;
}
.completion-fill {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #6366f1, #8b5cf6 60%, #22d3ee);
  transition: width 0.35s ease;
}
.completion-sub {
  margin-top: 8px;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}

/* ---- 卡片通用 ---- */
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
  border-radius: 11px;
  color: var(--brand-primary);
  background: linear-gradient(135deg, var(--el-color-primary-light-8), var(--el-color-primary-light-9));
  font-size: 18px;
}
.section-title {
  font-size: 15px;
  font-weight: 600;
  line-height: 1.45;
  color: var(--el-text-color-primary);
}
.section-sub {
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.55;
  color: var(--el-text-color-secondary);
}
.section-head .el-button {
  flex-shrink: 0;
  height: 34px;
  padding: 0 14px;
  border-radius: 9px;
  font-weight: 500;
}
.section-head .el-button .el-icon {
  margin-right: 5px;
}

/* ---- 表单 ---- */
.profile-form :deep(.el-form-item) {
  margin-bottom: 16px;
}
.profile-form :deep(.el-form-item__label) {
  display: block;
  margin-bottom: 6px;
  padding: 0;
  height: auto;
  font-size: 12.5px;
  font-weight: 500;
  line-height: 1.5;
  color: var(--el-text-color-regular);
}
:deep(.el-input__wrapper),
:deep(.el-textarea__inner) {
  border-radius: 9px;
  background: var(--el-fill-color-lighter);
  box-shadow: 0 0 0 1px var(--el-border-color-lighter) inset;
  transition: box-shadow 0.18s ease, background-color 0.18s ease;
}
:deep(.el-input__wrapper:hover),
:deep(.el-textarea__inner:hover) {
  box-shadow: 0 0 0 1px var(--el-color-primary-light-5) inset;
}
:deep(.el-input__wrapper.is-focus),
:deep(.el-textarea__inner:focus) {
  background: var(--el-bg-color);
  box-shadow: 0 0 0 1px var(--el-color-primary) inset, 0 0 0 3px var(--el-color-primary-light-9);
}
:deep(.el-input__inner) {
  font-size: 13px;
}
:deep(.el-textarea__inner) {
  padding: 10px 12px;
  font-size: 13px;
  line-height: 1.75;
}
.form-section-label {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.form-section-label span {
  position: relative;
  padding-left: 9px;
  font-size: 12.5px;
  font-weight: 700;
  line-height: 1.5;
  color: var(--el-text-color-primary);
}
.form-section-label span::before {
  content: '';
  position: absolute;
  left: 0;
  top: 50%;
  width: 3px;
  height: 11px;
  border-radius: 2px;
  transform: translateY(-50%);
  background: var(--brand-primary);
}
.form-section-label small {
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
.form-divider {
  height: 1px;
  margin: 2px 0 18px;
  background: var(--el-border-color-lighter);
}

/* ---- 底部双栏 ---- */
.lower-grid {
  display: grid;
  grid-template-columns: minmax(0, 0.92fr) minmax(0, 1.35fr);
  gap: 16px;
  align-items: stretch;
}
.lower-grid > .surface-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.lower-grid > .surface-card > .surface-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.prompt-card {
  align-self: stretch;
}
.prompt-card .surface-body {
  display: flex;
  flex-direction: column;
}
.answer-detail-card .section-head,
.prompt-card .section-head {
  align-items: flex-start;
}
.detail-body {
  padding-bottom: 18px;
}
.detail-levels {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 7px;
}
.detail-level {
  appearance: none;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 7px;
  padding: 11px 4px 9px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 11px;
  background: var(--el-fill-color-lighter);
  color: var(--el-text-color-secondary);
  font-family: inherit;
  cursor: pointer;
  transition: transform 0.16s ease, border-color 0.16s ease, background-color 0.16s ease, color 0.16s ease, box-shadow 0.16s ease;
}
.detail-level:hover {
  transform: translateY(-1px);
  border-color: var(--el-color-primary-light-5);
  color: var(--el-text-color-primary);
}
.detail-level:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}
.detail-level.active {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  color: var(--brand-primary);
  box-shadow: 0 4px 12px rgba(99, 102, 241, 0.13);
}
.detail-level-bars {
  display: flex;
  align-items: flex-end;
  gap: 2px;
  height: 16px;
}
.detail-level-bars i {
  display: block;
  width: 4px;
  border-radius: 2px;
  background: var(--el-border-color);
  transition: background-color 0.16s ease;
}
.detail-level-bars i:nth-child(1) { height: 5px; }
.detail-level-bars i:nth-child(2) { height: 8px; }
.detail-level-bars i:nth-child(3) { height: 11px; }
.detail-level-bars i:nth-child(4) { height: 14px; }
.detail-level-bars i:nth-child(5) { height: 17px; }
.detail-level-bars i.on {
  background: var(--brand-primary);
}
.detail-level-label {
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1.35;
  white-space: nowrap;
}
.detail-hint {
  margin-top: 16px;
  padding: 12px 13px;
  border-radius: 11px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-lighter);
}
.detail-hint-title {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.5;
  color: var(--el-text-color-primary);
}
.detail-hint-title .el-icon {
  color: var(--brand-primary);
  font-size: 14px;
}
.detail-hint-text {
  margin-top: 5px;
  font-size: 12.5px;
  line-height: 1.75;
  color: var(--el-text-color-secondary);
}
.detail-example {
  margin-top: 11px;
  padding: 11px 13px 12px;
  border-radius: 11px;
  border: 1px dashed var(--el-border-color);
  background: var(--el-bg-color);
}
.detail-example-top {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  margin-bottom: 8px;
}
.detail-example-tag {
  flex-shrink: 0;
  padding: 1px 6px;
  border-radius: 5px;
  background: var(--el-color-primary-light-9);
  color: var(--brand-primary);
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.7;
  white-space: nowrap;
}
.detail-example-question {
  font-size: 11.5px;
  line-height: 1.65;
  color: var(--el-text-color-secondary);
}
.detail-example-answer {
  max-height: 136px;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding-left: 10px;
  padding-right: 7px;
  border-left: 2px solid var(--el-color-primary-light-5);
  font-size: 12.5px;
  line-height: 1.82;
  color: var(--el-text-color-regular);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  scrollbar-width: thin;
  scrollbar-color: var(--el-border-color-dark, var(--el-border-color)) transparent;
}
.detail-example-answer::-webkit-scrollbar {
  width: 6px;
}
.detail-example-answer::-webkit-scrollbar-track {
  background: transparent;
}
.detail-example-answer::-webkit-scrollbar-thumb {
  border-radius: 999px;
  background: var(--el-border-color-dark, var(--el-border-color));
}
.detail-example-answer::-webkit-scrollbar-thumb:hover {
  background: var(--el-color-primary-light-5);
}
.detail-example-prefix {
  color: var(--brand-primary);
  font-weight: 600;
}
.detail-footnote {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: auto;
  padding-top: 12px;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
.detail-footnote .el-icon {
  flex-shrink: 0;
  font-size: 13px;
}
.prompt-count {
  flex-shrink: 0;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}
.prompt-input :deep(.el-textarea__inner) {
  font-size: 13.5px;
  line-height: 1.85;
  padding: 12px 14px;
  min-height: 228px !important;
}
.prompt-input {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  width: 100%;
}
.prompt-input :deep(.el-textarea__inner) {
  flex: 1 1 auto;
  height: auto;
}
.prompt-actions {
  display: flex;
  flex-direction: column;
  gap: 11px;
  margin-top: 15px;
}
.prompt-action-buttons {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.prompt-action-buttons .el-button {
  min-width: 136px;
  height: 38px;
  border-radius: 10px;
  font-weight: 600;
}
.prompt-action-buttons .el-button .el-icon {
  margin-right: 5px;
}
.updated-at {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}

@media (max-width: 1080px) {
  .lower-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 860px) {
  .profile-hero {
    flex-wrap: wrap;
    align-items: flex-start;
  }
  .profile-side {
    width: 100%;
    padding-left: 0;
    padding-top: 14px;
    border-left: none;
    border-top: 1px solid var(--el-border-color-lighter);
  }
}
@media (max-width: 600px) {
  .section-head {
    flex-wrap: wrap;
  }
  .section-head .el-button {
    margin-left: 48px;
  }
  .detail-levels {
    gap: 5px;
  }
  .detail-level {
    padding: 9px 2px 8px;
  }
  .detail-level-label {
    font-size: 10.5px;
  }
  .profile-avatar {
    width: 50px;
    height: 50px;
    border-radius: 15px;
    font-size: 21px;
  }
}
</style>
