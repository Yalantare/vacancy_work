<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { api } from './api'
import { messages } from './i18n'

const lang = ref(localStorage.getItem('hrai_lang') || 'ru')
const t = computed(() => messages[lang.value])

function setLang(l) {
  lang.value = l
  localStorage.setItem('hrai_lang', l)
}

const health = ref({ dogai_configured: false, hh_oauth_ready: false, hh_token_configured: false, hh_account: '' })
const vacancies = ref([])
const activeVacancy = ref(null)
const loading = ref(false)
const errorMsg = ref('')

// Создание вакансии
const showNewForm = ref(false)
const hhImportInput = ref('')
const showRawParser = ref(false)
const rawVacancyText = ref('')
const vacForm = ref({
  title: '',
  company_description: '',
  responsibilities: '',
  requirements: '',
  candidate_profile: '',
  hh_vacancy_id: '',
  auto_sync_hh: false,
  auto_reject: false
})

// Панели редактирования вакансии, шаблонов, добавления и поиска резюме
const showEditVacancy = ref(false)
const editThesesText = ref('')
const editFiltersText = ref('')

const showTemplates = ref(false)
const showResumeBox = ref(false)

const resumeInputName = ref('')
const resumeInputText = ref('')
const editingContactsId = ref(null)
const copiedId = ref('')

let pollTimer = null

onMounted(async () => {
  const params = new URLSearchParams(window.location.search)
  if (params.get('hh_error')) {
    errorMsg.value = `hh.ru OAuth: ${params.get('hh_error')}`
    window.history.replaceState({}, '', window.location.pathname)
  } else if (params.get('hh_connected')) {
    window.history.replaceState({}, '', window.location.pathname)
  }
  try {
    health.value = await api.health()
    await loadVacancies()
  } catch (e) {
    errorMsg.value = e.message
  }
  // Мягкое обновление списка при включенной фоновой синхронизации hh.ru
  pollTimer = setInterval(async () => {
    if (activeVacancy.value?.auto_sync_hh && !loading.value && !showEditVacancy.value && !showTemplates.value) {
      try {
        activeVacancy.value = await api.getVacancy(activeVacancy.value.id)
      } catch (_) {}
    }
  }, 30000)
})

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
})

async function loadVacancies() {
  vacancies.value = await api.listVacancies()
  if (vacancies.value.length && !activeVacancy.value) {
    await selectVacancy(vacancies.value[0].id)
  } else if (!vacancies.value.length) {
    activeVacancy.value = null
    showNewForm.value = true
  }
}

async function selectVacancy(id) {
  errorMsg.value = ''
  showNewForm.value = false
  showEditVacancy.value = false
  activeVacancy.value = await api.getVacancy(id)
  syncEditStrings()
}

function syncEditStrings() {
  if (!activeVacancy.value) return
  editThesesText.value = (activeVacancy.value.ai_theses || []).join('\n')
  editFiltersText.value = (activeVacancy.value.ai_filters || []).join('\n')
}

async function handleHhLogin() {
  errorMsg.value = ''
  try {
    const { url } = await api.getHhOauthUrl()
    window.location.href = url
  } catch (e) {
    errorMsg.value = e.message
  }
}

async function handleHhLogout() {
  try {
    const st = await api.logoutHh()
    Object.assign(health.value, st)
  } catch (e) {
    errorMsg.value = e.message
  }
}

async function handleImportHh() {
  if (!hhImportInput.value.trim()) return
  loading.value = true
  errorMsg.value = ''
  try {
    const imported = await api.importHhVacancy(hhImportInput.value)
    Object.assign(vacForm.value, imported)
  } catch (e) {
    errorMsg.value = e.message
    showRawParser.value = true
  } finally {
    loading.value = false
  }
}

async function handleParseRawVacancy() {
  if (!rawVacancyText.value.trim()) return
  loading.value = true
  errorMsg.value = ''
  try {
    const parsed = await api.parseVacancyText(rawVacancyText.value, lang.value)
    Object.assign(vacForm.value, parsed)
    const idMatch = hhImportInput.value.match(/vacancy\/(\d{6,12})/) || rawVacancyText.value.match(/vacancy\/(\d{6,12})/)
    if (idMatch && !vacForm.value.hh_vacancy_id) {
      vacForm.value.hh_vacancy_id = idMatch[1]
    }
    showRawParser.value = false
  } catch (e) {
    errorMsg.value = e.message
  } finally {
    loading.value = false
  }
}

async function handleCreateVacancy() {
  if (!vacForm.value.title.trim()) return
  loading.value = true
  errorMsg.value = ''
  try {
    const created = await api.createVacancy({ ...vacForm.value, lang: lang.value })
    vacForm.value = {
      title: '',
      company_description: '',
      responsibilities: '',
      requirements: '',
      candidate_profile: '',
      hh_vacancy_id: '',
      auto_sync_hh: false,
      auto_reject: false
    }
    showNewForm.value = false
    await loadVacancies()
    activeVacancy.value = created
    syncEditStrings()
  } catch (e) {
    errorMsg.value = e.message
  } finally {
    loading.value = false
  }
}

async function handleSaveVacancyInputs() {
  if (!activeVacancy.value) return
  loading.value = true
  errorMsg.value = ''
  try {
    const v = activeVacancy.value
    const theses = editThesesText.value.split('\n').map((s) => s.trim()).filter(Boolean)
    const filters = editFiltersText.value.split('\n').map((s) => s.trim()).filter(Boolean)
    activeVacancy.value = await api.updateVacancy(v.id, {
      title: v.title,
      company_description: v.company_description,
      responsibilities: v.responsibilities,
      requirements: v.requirements,
      candidate_profile: v.candidate_profile,
      ai_theses: theses,
      ai_filters: filters
    })
    syncEditStrings()
    showEditVacancy.value = false
    await loadVacancies()
  } catch (e) {
    errorMsg.value = e.message
  } finally {
    loading.value = false
  }
}

async function handleReanalyze() {
  if (!activeVacancy.value) return
  loading.value = true
  errorMsg.value = ''
  try {
    activeVacancy.value = await api.reanalyzeVacancy(activeVacancy.value.id, lang.value)
    syncEditStrings()
  } catch (e) {
    errorMsg.value = e.message
  } finally {
    loading.value = false
  }
}

async function handleResetTemplates(tplLang) {
  if (!activeVacancy.value) return
  loading.value = true
  try {
    activeVacancy.value = await api.resetTemplates(activeVacancy.value.id, tplLang)
  } catch (e) {
    errorMsg.value = e.message
  } finally {
    loading.value = false
  }
}

async function handleSaveSettings() {
  if (!activeVacancy.value) return
  loading.value = true
  try {
    const v = activeVacancy.value
    activeVacancy.value = await api.updateVacancy(v.id, {
      hh_vacancy_id: v.hh_vacancy_id,
      auto_sync_hh: v.auto_sync_hh,
      auto_reject: v.auto_reject,
      invite_template: v.invite_template,
      reject_template: v.reject_template,
      letter_template: v.letter_template
    })
    showTemplates.value = false
  } catch (e) {
    errorMsg.value = e.message
  } finally {
    loading.value = false
  }
}

async function handleDeleteVacancy() {
  if (!activeVacancy.value) return
  await api.deleteVacancy(activeVacancy.value.id)
  activeVacancy.value = null
  await loadVacancies()
}

async function handleAddResumeText() {
  if (!resumeInputText.value.trim() || !activeVacancy.value) return
  loading.value = true
  errorMsg.value = ''
  try {
    await api.addCandidate(activeVacancy.value.id, {
      full_name: resumeInputName.value,
      resume_text: resumeInputText.value,
      source: 'manual',
      lang: lang.value
    })
    resumeInputName.value = ''
    resumeInputText.value = ''
    showResumeBox.value = false
    await selectVacancy(activeVacancy.value.id)
    await loadVacancies()
  } catch (e) {
    errorMsg.value = e.message
  } finally {
    loading.value = false
  }
}

async function handleFilesUpload(event) {
  const files = Array.from(event.target.files || [])
  if (!files.length || !activeVacancy.value) return
  loading.value = true
  errorMsg.value = ''
  try {
    await api.uploadResumes(activeVacancy.value.id, files, lang.value)
    await selectVacancy(activeVacancy.value.id)
    await loadVacancies()
  } catch (e) {
    errorMsg.value = e.message
  } finally {
    event.target.value = ''
    loading.value = false
  }
}

async function handleSyncHh() {
  if (!activeVacancy.value) return
  loading.value = true
  errorMsg.value = ''
  try {
    await api.syncHh(activeVacancy.value.id, lang.value)
    await selectVacancy(activeVacancy.value.id)
    await loadVacancies()
  } catch (e) {
    errorMsg.value = e.message
  } finally {
    loading.value = false
  }
}

function toggleEditContacts(cand) {
  cand.contacts = cand.contacts || { phone: '', email: '', telegram: '', whatsapp: '', hh_url: '' }
  editingContactsId.value = editingContactsId.value === cand.id ? null : cand.id
}

async function handleSaveContacts(cand) {
  const updated = await api.updateCandidate(cand.id, { contacts: cand.contacts })
  Object.assign(cand, updated)
  editingContactsId.value = null
}

async function setCandidateStatus(cand, status) {
  loading.value = true
  try {
    const updated = await api.updateCandidate(cand.id, {
      status,
      outreach_message: cand.outreach_message,
      send_to_hh: true
    })
    Object.assign(cand, updated)
  } catch (e) {
    errorMsg.value = e.message
  } finally {
    loading.value = false
  }
}

async function handleSaveComment(cand) {
  const updated = await api.updateCandidate(cand.id, {
    recruiter_comment: cand.recruiter_comment || ''
  })
  Object.assign(cand, updated)
}

async function handleGenerateLetter(cand) {
  loading.value = true
  errorMsg.value = ''
  try {
    const updated = await api.generateCoverLetter(cand.id, {
      recruiter_comment: cand.recruiter_comment || '',
      template: activeVacancy.value.letter_template || '',
      lang: lang.value
    })
    Object.assign(cand, updated)
  } catch (e) {
    errorMsg.value = e.message
  } finally {
    loading.value = false
  }
}

async function handleSaveLetter(cand) {
  const updated = await api.updateCandidate(cand.id, {
    recruiter_comment: cand.recruiter_comment,
    cover_letter: cand.cover_letter
  })
  Object.assign(cand, updated)
}

async function handleRemoveCandidate(candId) {
  await api.deleteCandidate(candId)
  await selectVacancy(activeVacancy.value.id)
  await loadVacancies()
}

function hasAnyContact(cand) {
  const c = cand.contacts || {}
  return Boolean(c.phone || c.email || c.telegram || c.whatsapp || c.hh_url)
}

function copyText(text, key) {
  navigator.clipboard.writeText(text || '')
  copiedId.value = key
  setTimeout(() => {
    if (copiedId.value === key) copiedId.value = ''
  }, 1500)
}

function telegramHref(cand) {
  const tg = (cand.contacts?.telegram || '').replace(/^@/, '')
  if (!tg) return ''
  return `https://t.me/${tg}?text=${encodeURIComponent(cand.outreach_message || '')}`
}

function whatsappHref(cand) {
  const digits = (cand.contacts?.whatsapp || cand.contacts?.phone || '').replace(/\D/g, '')
  if (!digits) return ''
  return `https://wa.me/${digits}?text=${encodeURIComponent(cand.outreach_message || '')}`
}

function emailHref(cand) {
  const email = cand.contacts?.email
  if (!email) return ''
  const subj = encodeURIComponent(activeVacancy.value?.title || 'Job Opportunity')
  const body = encodeURIComponent(cand.outreach_message || '')
  return `mailto:${email}?subject=${subj}&body=${body}`
}
</script>

<template>
  <div>
    <header class="topbar">
      <div class="brand">
        <h1>{{ t.appTitle }}</h1>
        <span>{{ t.appSub }}</span>
      </div>
      <div class="top-right">
        <span v-if="health.hh_token_configured" class="status-pill ok">
          hh.ru: {{ health.hh_account || 'OK' }}
          <button
            style="background: none; border: none; cursor: pointer; margin-left: 4px; color: inherit"
            :title="t.hhDisconnectTitle"
            @click="handleHhLogout"
          >✕</button>
        </span>
        <button v-else-if="health.hh_oauth_ready" class="btn" @click="handleHhLogin">
          {{ t.hhConnectBtn }}
        </button>
        <span class="status-pill" :class="health.dogai_configured ? 'ok' : 'demo'">
          {{ health.dogai_configured ? t.dogaiOnline : t.dogaiDemo }}
        </span>
        <div class="lang-switch">
          <button :class="{ active: lang === 'ru' }" @click="setLang('ru')">RU</button>
          <button :class="{ active: lang === 'en' }" @click="setLang('en')">EN</button>
        </div>
      </div>
    </header>

    <main class="layout">
      <!-- Список вакансий -->
      <aside class="sidebar">
        <div class="between">
          <h3 style="margin: 0">{{ t.vacancies }}</h3>
          <button class="btn btn-primary" @click="showNewForm = true">{{ t.newVacancy }}</button>
        </div>

        <div class="vac-list">
          <div
            v-for="v in vacancies"
            :key="v.id"
            class="vac-item"
            :class="{ active: activeVacancy?.id === v.id && !showNewForm }"
            @click="selectVacancy(v.id)"
          >
            <div class="vac-item-title">{{ v.title }}</div>
            <div class="vac-item-meta">{{ t.candidates }}: {{ v.candidates_count }}</div>
          </div>
          <p v-if="!vacancies.length" class="muted">{{ t.noVacancies }}</p>
        </div>
      </aside>

      <!-- Основная рабочая область -->
      <section class="main-col">
        <div v-if="errorMsg" class="error-bar">{{ errorMsg }}</div>

        <!-- Форма новой вакансии -->
        <div v-if="showNewForm" class="card">
          <h3>{{ t.newVacancy }}</h3>

          <div class="row" style="margin-bottom: 12px">
            <input
              v-model="hhImportInput"
              type="text"
              :placeholder="t.hhImportPlaceholder"
              style="flex: 1"
            />
            <button class="btn" :disabled="loading" @click="handleImportHh">
              {{ t.importHhBtn }}
            </button>
            <button class="btn" type="button" @click="showRawParser = !showRawParser">
              {{ t.rawVacancyToggle }}
            </button>
          </div>

          <div v-if="showRawParser" class="sub-box form-grid" style="margin-bottom: 14px">
            <textarea
              v-model="rawVacancyText"
              rows="5"
              :placeholder="t.rawVacancyPlaceholder"
            ></textarea>
            <div class="row">
              <button class="btn btn-primary" :disabled="loading || !rawVacancyText.trim()" @click="handleParseRawVacancy">
                {{ t.parseRawBtn }}
              </button>
              <button class="btn" type="button" @click="showRawParser = false">{{ t.cancelBtn }}</button>
            </div>
          </div>

          <div class="form-grid">
            <div>
              <label>{{ t.title }} *</label>
              <input v-model="vacForm.title" type="text" placeholder="Middle Python / FastAPI Developer" />
            </div>
            <div>
              <label>{{ t.company }}</label>
              <textarea v-model="vacForm.company_description" rows="2"></textarea>
            </div>
            <div>
              <label>{{ t.responsibilities }}</label>
              <textarea v-model="vacForm.responsibilities" rows="3"></textarea>
            </div>
            <div>
              <label>{{ t.requirements }}</label>
              <textarea v-model="vacForm.requirements" rows="3" placeholder="Python 3.11+, FastAPI, PostgreSQL, Docker..."></textarea>
            </div>
            <div>
              <label>{{ t.candidateProfile }}</label>
              <textarea v-model="vacForm.candidate_profile" rows="2" placeholder="Опыт от 2 лет, удаленка, РФ/СНГ..."></textarea>
            </div>
            <div class="row">
              <label class="row" style="color: var(--text); cursor: pointer">
                <input v-model="vacForm.auto_sync_hh" type="checkbox" />
                {{ t.autoSyncHh }}
              </label>
              <label class="row" style="color: var(--text); cursor: pointer">
                <input v-model="vacForm.auto_reject" type="checkbox" />
                {{ t.autoReject }}
              </label>
            </div>
            <div class="row">
              <button class="btn btn-primary" :disabled="loading || !vacForm.title" @click="handleCreateVacancy">
                {{ t.createBtn }}
              </button>
              <button v-if="activeVacancy" class="btn" @click="showNewForm = false">{{ t.cancelBtn }}</button>
            </div>
          </div>
        </div>

        <!-- Активная вакансия -->
        <template v-else-if="activeVacancy">
          <div class="card">
            <div class="between">
              <div>
                <h2 style="margin-bottom: 4px">{{ activeVacancy.title }}</h2>
                <div v-if="activeVacancy.company_description" class="muted">
                  {{ activeVacancy.company_description }}
                </div>
              </div>
              <div class="row">
                <button class="btn" @click="showEditVacancy = !showEditVacancy">{{ t.editVacancyBtn }}</button>
                <button class="btn" :disabled="loading" @click="handleReanalyze">{{ t.reanalyze }}</button>
                <button class="btn" @click="showTemplates = !showTemplates">{{ t.templatesBtn }}</button>
                <button class="btn btn-danger" @click="handleDeleteVacancy">{{ t.deleteVacancy }}</button>
              </div>
            </div>

            <!-- Ключевые тезисы и фильтры от ИИ -->
            <div style="margin-top: 12px">
              <label>{{ t.theses }}</label>
              <div class="chips">
                <span v-for="(item, idx) in activeVacancy.ai_theses" :key="idx" class="chip">{{ item }}</span>
              </div>
            </div>

            <div style="margin-top: 10px">
              <label>{{ t.filters }}</label>
              <div class="chips">
                <span v-for="(f, idx) in activeVacancy.ai_filters" :key="idx" class="chip match">{{ f }}</span>
              </div>
            </div>

            <!-- Редактирование вводных вакансии и зафиксированных тезисов/фильтров -->
            <div v-if="showEditVacancy" class="sub-box form-grid">
              <div>
                <label>{{ t.title }}</label>
                <input v-model="activeVacancy.title" type="text" />
              </div>
              <div>
                <label>{{ t.company }}</label>
                <textarea v-model="activeVacancy.company_description" rows="2"></textarea>
              </div>
              <div>
                <label>{{ t.responsibilities }}</label>
                <textarea v-model="activeVacancy.responsibilities" rows="3"></textarea>
              </div>
              <div>
                <label>{{ t.requirements }}</label>
                <textarea v-model="activeVacancy.requirements" rows="3"></textarea>
              </div>
              <div>
                <label>{{ t.candidateProfile }}</label>
                <textarea v-model="activeVacancy.candidate_profile" rows="2"></textarea>
              </div>
              <div class="row" style="align-items: flex-start">
                <div style="flex: 1">
                  <label>{{ t.thesesEditLabel }}</label>
                  <textarea v-model="editThesesText" rows="4"></textarea>
                </div>
                <div style="flex: 1">
                  <label>{{ t.filtersEditLabel }}</label>
                  <textarea v-model="editFiltersText" rows="4"></textarea>
                </div>
              </div>
              <div class="row">
                <button class="btn btn-primary" :disabled="loading" @click="handleSaveVacancyInputs">
                  {{ t.saveVacancyBtn }}
                </button>
                <button class="btn" @click="showEditVacancy = false">{{ t.cancelBtn }}</button>
              </div>
            </div>

            <!-- Редактируемые шаблоны и настройки hh -->
            <div v-if="showTemplates" class="sub-box form-grid">
              <div class="between">
                <div style="flex: 1; min-width: 200px">
                  <label>{{ t.hhVacancyId }}</label>
                  <input v-model="activeVacancy.hh_vacancy_id" type="text" placeholder="108452319" />
                </div>
                <div class="row" style="margin-top: 16px">
                  <button class="btn" @click="handleResetTemplates('ru')">{{ t.loadRuTpl }}</button>
                  <button class="btn" @click="handleResetTemplates('en')">{{ t.loadEnTpl }}</button>
                </div>
              </div>
              <div class="row">
                <label class="row" style="color: var(--text); cursor: pointer">
                  <input v-model="activeVacancy.auto_sync_hh" type="checkbox" />
                  {{ t.autoSyncHh }}
                </label>
                <label class="row" style="color: var(--text); cursor: pointer">
                  <input v-model="activeVacancy.auto_reject" type="checkbox" />
                  {{ t.autoReject }}
                </label>
              </div>
              <div>
                <label>{{ t.inviteTpl }}</label>
                <textarea v-model="activeVacancy.invite_template" rows="2"></textarea>
              </div>
              <div>
                <label>{{ t.rejectTpl }}</label>
                <textarea v-model="activeVacancy.reject_template" rows="2"></textarea>
              </div>
              <div>
                <label>{{ t.letterTpl }}</label>
                <textarea v-model="activeVacancy.letter_template" rows="3"></textarea>
              </div>
              <div>
                <button class="btn btn-primary" :disabled="loading" @click="handleSaveSettings">
                  {{ t.saveTemplates }}
                </button>
              </div>
            </div>
          </div>

          <!-- Панель загрузки резюме, откликов и поиска -->
          <div class="card">
            <div class="between">
              <h3 style="margin: 0">{{ t.candidates }} ({{ activeVacancy.candidates?.length || 0 }})</h3>
              <div class="row">
                <button class="btn btn-primary" @click="showResumeBox = !showResumeBox">
                  {{ t.addResumeText }}
                </button>
                <label class="btn" style="margin: 0">
                  {{ t.uploadFile }}
                  <input type="file" multiple accept=".pdf,.docx,.txt" hidden @change="handleFilesUpload" />
                </label>
                <button class="btn" :disabled="loading" @click="handleSyncHh">
                  {{ t.syncHh }}
                </button>
              </div>
            </div>

            <!-- Ручная вставка текста резюме -->
            <div v-if="showResumeBox" class="sub-box form-grid">
              <div>
                <label>{{ t.candidateNameOpt }}</label>
                <input v-model="resumeInputName" type="text" />
              </div>
              <div>
                <textarea v-model="resumeInputText" rows="5" :placeholder="t.resumePlaceholder"></textarea>
              </div>
              <div class="row">
                <button class="btn btn-primary" :disabled="loading || !resumeInputText" @click="handleAddResumeText">
                  {{ t.analyzeBtn }}
                </button>
                <button class="btn" @click="showResumeBox = false">{{ t.cancelBtn }}</button>
              </div>
            </div>

            <p v-if="!activeVacancy.candidates?.length" class="muted" style="margin-top: 14px">
              {{ t.noCandidates }}
            </p>

            <!-- Карточки кандидатов -->
            <div v-for="cand in activeVacancy.candidates" :key="cand.id" class="cand-card">
              <div class="between">
                <div class="row">
                  <strong style="font-size: 16px">{{ cand.full_name }}</strong>
                  <span class="badge" :class="cand.verdict">
                    {{ t[cand.verdict] }} · {{ cand.relevance_score }}%
                  </span>
                  <span class="chip">{{ t['status_' + cand.status] || cand.status }}</span>
                  <span class="muted">({{ cand.source }})</span>
                </div>
                <button class="btn btn-danger" style="padding: 4px 8px" @click="handleRemoveCandidate(cand.id)">
                  ✕
                </button>
              </div>

              <!-- Явный вывод контактов кандидата + редактирование -->
              <div class="row" style="margin-top: 8px">
                <span class="muted" style="font-weight: 600">{{ t.contactsTitle }}:</span>
                <span v-if="cand.contacts?.phone" class="chip">📞 {{ cand.contacts.phone }}</span>
                <span v-if="cand.contacts?.email" class="chip">✉️ {{ cand.contacts.email }}</span>
                <span v-if="cand.contacts?.telegram" class="chip">TG: @{{ cand.contacts.telegram.replace(/^@/, '') }}</span>
                <span v-if="cand.contacts?.whatsapp" class="chip">WA: {{ cand.contacts.whatsapp }}</span>
                <a v-if="cand.contacts?.hh_url" class="chip" :href="cand.contacts.hh_url" target="_blank">hh.ru ↗</a>
                <span v-if="!hasAnyContact(cand)" class="muted">{{ t.noContacts }}</span>
                <button class="btn" style="padding: 3px 8px; font-size: 12px" @click="toggleEditContacts(cand)">
                  {{ t.editContacts }}
                </button>
              </div>

              <div v-if="editingContactsId === cand.id" class="sub-box">
                <div class="row">
                  <input v-model="cand.contacts.phone" type="text" placeholder="Телефон / Phone" style="flex: 1" />
                  <input v-model="cand.contacts.email" type="text" placeholder="Email" style="flex: 1" />
                  <input v-model="cand.contacts.telegram" type="text" placeholder="Telegram (@username)" style="flex: 1" />
                  <input v-model="cand.contacts.whatsapp" type="text" placeholder="WhatsApp (7999...)" style="flex: 1" />
                  <button class="btn btn-primary" @click="handleSaveContacts(cand)">{{ t.saveContacts }}</button>
                </div>
              </div>

              <p style="margin: 8px 0; font-size: 14px">{{ cand.ai_summary }}</p>

              <div v-if="cand.matched_skills?.length" style="margin-top: 6px">
                <label>{{ t.matched }}</label>
                <div class="chips">
                  <span v-for="(s, i) in cand.matched_skills" :key="i" class="chip match">✓ {{ s }}</span>
                </div>
              </div>

              <div v-if="cand.missing_skills?.length" style="margin-top: 6px">
                <label>{{ t.missing }}</label>
                <div class="chips">
                  <span v-for="(s, i) in cand.missing_skills" :key="i" class="chip miss">— {{ s }}</span>
                </div>
              </div>

              <!-- Приглашение / отказ + каналы связи -->
              <div class="sub-box">
                <label>{{ t.outreachTitle }}</label>
                <textarea v-model="cand.outreach_message" rows="2"></textarea>
                <div class="row" style="margin-top: 6px">
                  <button class="btn btn-success" :disabled="loading" @click="setCandidateStatus(cand, 'invited')">
                    {{ t.inviteAction }}
                  </button>
                  <button class="btn btn-danger" :disabled="loading" @click="setCandidateStatus(cand, 'rejected')">
                    {{ t.rejectAction }}
                  </button>
                  <button class="btn" @click="copyText(cand.outreach_message, 'out_' + cand.id)">
                    {{ copiedId === 'out_' + cand.id ? t.copied : t.copyBtn }}
                  </button>

                  <a v-if="cand.contacts?.hh_url" class="btn" :href="cand.contacts.hh_url" target="_blank">hh.ru ↗</a>
                  <a v-if="telegramHref(cand)" class="btn" :href="telegramHref(cand)" target="_blank">Telegram ↗</a>
                  <a v-if="whatsappHref(cand)" class="btn" :href="whatsappHref(cand)" target="_blank">WhatsApp ↗</a>
                  <a v-if="emailHref(cand)" class="btn" :href="emailHref(cand)">Email ↗</a>
                </div>
              </div>

              <!-- Сопроводительное / рекомендательное письмо для ЛПР -->
              <div class="sub-box">
                <label>{{ t.lprTitle }}</label>
                <div class="row" style="margin-bottom: 8px">
                  <input
                    v-model="cand.recruiter_comment"
                    type="text"
                    :placeholder="t.commentPlaceholder"
                    style="flex: 1"
                  />
                  <button class="btn" @click="handleSaveComment(cand)">{{ t.saveComment }}</button>
                  <button class="btn btn-primary" :disabled="loading" @click="handleGenerateLetter(cand)">
                    {{ t.generateLetter }}
                  </button>
                </div>

                <div v-if="cand.cover_letter">
                  <textarea v-model="cand.cover_letter" rows="4"></textarea>
                  <div class="row" style="margin-top: 6px">
                    <button class="btn" @click="handleSaveLetter(cand)">{{ t.saveLetter }}</button>
                    <button class="btn" @click="copyText(cand.cover_letter, 'let_' + cand.id)">
                      {{ copiedId === 'let_' + cand.id ? t.copied : t.copyBtn }}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </template>
      </section>
    </main>
  </div>
</template>
