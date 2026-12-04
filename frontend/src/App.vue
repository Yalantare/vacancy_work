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

const health = ref({
  ai_configured: false,
  hh_oauth_ready: false,
  hh_token_configured: false,
  hh_account: ''
})
const vacancies = ref([])
const activeVacancy = ref(null)

// Состояние загрузки (какая кнопка нажата + понятный текст операции) и уведомления
const busyKey = ref('')
const busyLabel = ref('')
const loading = computed(() => Boolean(busyKey.value))
const errorMsg = ref('')
const okMsg = ref('')
let okTimer = null

function notifyOk(msg) {
  okMsg.value = msg
  if (okTimer) clearTimeout(okTimer)
  okTimer = setTimeout(() => {
    if (okMsg.value === msg) okMsg.value = ''
  }, 4500)
}

async function runAction(key, label, fn) {
  if (busyKey.value) return
  busyKey.value = key
  busyLabel.value = label
  errorMsg.value = ''
  try {
    return await fn()
  } catch (e) {
    okMsg.value = ''
    errorMsg.value = e.message || String(e)
    throw e
  } finally {
    busyKey.value = ''
    busyLabel.value = ''
  }
}

// Форма создания новой вакансии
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

// Черновик редактирования вводных и фильтров вакансии (чтобы «Отмена» не портила карточку)
const showEditVacancy = ref(false)
const editVacForm = ref({
  title: '',
  company_description: '',
  responsibilities: '',
  requirements: '',
  candidate_profile: '',
  thesesText: '',
  filtersText: ''
})

// Черновик шаблонов и настроек hh.ru
const showTemplates = ref(false)
const tplForm = ref({
  hh_vacancy_id: '',
  auto_sync_hh: false,
  auto_reject: false,
  invite_template: '',
  reject_template: '',
  letter_template: ''
})

// Добавление резюме и редактирование контактов кандидата
const showResumeBox = ref(false)
const resumeInputName = ref('')
const resumeInputText = ref('')

const editingContactsId = ref(null)
const contactsDraft = ref({ phone: '', email: '', telegram: '', whatsapp: '', hh_url: '' })
const copiedId = ref('')

let pollTimer = null

function renderTemplateText(tpl, cand, vac) {
  let result = tpl || ''
  const vars = {
    name: cand?.full_name || '',
    vacancy: vac?.title || '',
    summary: cand?.ai_summary || '',
    matched: (cand?.matched_skills || []).join(', ')
  }
  for (const [k, v] of Object.entries(vars)) {
    result = result.split(`{${k}}`).join(String(v))
  }
  return result.trim()
}

onMounted(async () => {
  const params = new URLSearchParams(window.location.search)
  if (params.get('hh_error')) {
    errorMsg.value = `hh.ru OAuth: ${params.get('hh_error')}`
    window.history.replaceState({}, '', window.location.pathname)
  } else if (params.get('hh_connected')) {
    notifyOk('hh.ru подключен!')
    window.history.replaceState({}, '', window.location.pathname)
  }

  await runAction('init', t.value.busyInit, async () => {
    health.value = await api.health()
    await loadVacancies()
  }).catch(() => {})

  // Мягкое фоновое обновление списка кандидатов при включенной автоподгрузке hh.ru
  pollTimer = setInterval(async () => {
    if (
      activeVacancy.value?.auto_sync_hh &&
      !loading.value &&
      !showEditVacancy.value &&
      !showTemplates.value &&
      !editingContactsId.value
    ) {
      try {
        activeVacancy.value = await api.getVacancy(activeVacancy.value.id)
      } catch (_) {}
    }
  }, 30000)
})

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
  if (okTimer) clearTimeout(okTimer)
})

async function loadVacancies() {
  vacancies.value = await api.listVacancies()
  if (vacancies.value.length && !activeVacancy.value) {
    activeVacancy.value = await api.getVacancy(vacancies.value[0].id)
  } else if (!vacancies.value.length) {
    activeVacancy.value = null
    showNewForm.value = true
  }
}

function openNewVacancyForm() {
  errorMsg.value = ''
  okMsg.value = ''
  showEditVacancy.value = false
  showTemplates.value = false
  showResumeBox.value = false
  showNewForm.value = true
}

async function selectVacancy(id) {
  if (loading.value) return
  showNewForm.value = false
  showEditVacancy.value = false
  showTemplates.value = false
  showResumeBox.value = false
  editingContactsId.value = null
  await runAction('select_vac_' + id, t.value.busySelectVacancy, async () => {
    activeVacancy.value = await api.getVacancy(id)
  }).catch(() => {})
}

function toggleEditVacancyPanel() {
  if (!activeVacancy.value) return
  if (showEditVacancy.value) {
    showEditVacancy.value = false
    return
  }
  const v = activeVacancy.value
  editVacForm.value = {
    title: v.title || '',
    company_description: v.company_description || '',
    responsibilities: v.responsibilities || '',
    requirements: v.requirements || '',
    candidate_profile: v.candidate_profile || '',
    thesesText: (v.ai_theses || []).join('\n'),
    filtersText: (v.ai_filters || []).join('\n')
  }
  showTemplates.value = false
  showEditVacancy.value = true
}

function toggleTemplatesPanel() {
  if (!activeVacancy.value) return
  if (showTemplates.value) {
    showTemplates.value = false
    return
  }
  const v = activeVacancy.value
  tplForm.value = {
    hh_vacancy_id: v.hh_vacancy_id || '',
    auto_sync_hh: Boolean(v.auto_sync_hh),
    auto_reject: Boolean(v.auto_reject),
    invite_template: v.invite_template || '',
    reject_template: v.reject_template || '',
    letter_template: v.letter_template || ''
  }
  showEditVacancy.value = false
  showTemplates.value = true
}

async function handleHhLogin() {
  await runAction('hh_login', t.value.busyHhOauth, async () => {
    const { url } = await api.getHhOauthUrl()
    window.location.href = url
  }).catch(() => {})
}

async function handleHhLogout() {
  await runAction('hh_logout', t.value.busyHhOauth, async () => {
    const st = await api.logoutHh()
    Object.assign(health.value, st)
    notifyOk(t.value.doneHhDisconnected)
  }).catch(() => {})
}

async function handleImportHh() {
  if (!hhImportInput.value.trim()) {
    errorMsg.value = t.value.enterHhUrlHint
    return
  }
  await runAction('import_hh', t.value.busyImportHh, async () => {
    const imported = await api.importHhVacancy(hhImportInput.value)
    Object.assign(vacForm.value, imported)
    notifyOk(t.value.doneHhImported)
  }).catch(() => {
    showRawParser.value = true
  })
}

async function handleParseRawVacancy() {
  if (!rawVacancyText.value.trim()) {
    errorMsg.value = t.value.enterRawTextHint
    return
  }
  await runAction('parse_raw', t.value.busyParseRaw, async () => {
    const parsed = await api.parseVacancyText(rawVacancyText.value, lang.value)
    Object.assign(vacForm.value, parsed)
    const idMatch =
      hhImportInput.value.match(/vacancy\/(\d{6,12})/) ||
      rawVacancyText.value.match(/vacancy\/(\d{6,12})/)
    if (idMatch && !vacForm.value.hh_vacancy_id) {
      vacForm.value.hh_vacancy_id = idMatch[1]
    }
    showRawParser.value = false
    notifyOk(t.value.doneRawParsed)
  }).catch(() => {})
}

async function handleCreateVacancy() {
  if (!vacForm.value.title.trim()) {
    errorMsg.value = t.value.enterTitleHint
    return
  }
  await runAction('create_vac', t.value.busyCreateVacancy, async () => {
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
    hhImportInput.value = ''
    rawVacancyText.value = ''
    showRawParser.value = false
    showNewForm.value = false
    vacancies.value = await api.listVacancies()
    activeVacancy.value = created
    notifyOk(t.value.doneVacancyCreated)
  }).catch(() => {})
}

async function handleSaveVacancyInputs() {
  if (!activeVacancy.value) return
  if (!editVacForm.value.title.trim()) {
    errorMsg.value = t.value.enterTitleHint
    return
  }
  await runAction('save_vac', t.value.busySaveVacancy, async () => {
    const theses = editVacForm.value.thesesText.split('\n').map((s) => s.trim()).filter(Boolean)
    const filters = editVacForm.value.filtersText.split('\n').map((s) => s.trim()).filter(Boolean)
    activeVacancy.value = await api.updateVacancy(activeVacancy.value.id, {
      title: editVacForm.value.title,
      company_description: editVacForm.value.company_description,
      responsibilities: editVacForm.value.responsibilities,
      requirements: editVacForm.value.requirements,
      candidate_profile: editVacForm.value.candidate_profile,
      ai_theses: theses,
      ai_filters: filters
    })
    showEditVacancy.value = false
    vacancies.value = await api.listVacancies()
    notifyOk(t.value.doneVacancySaved)
  }).catch(() => {})
}

async function handleReanalyze() {
  if (!activeVacancy.value) return
  await runAction('reanalyze', t.value.busyReanalyze, async () => {
    activeVacancy.value = await api.reanalyzeVacancy(activeVacancy.value.id, lang.value)
    if (showEditVacancy.value) {
      editVacForm.value.thesesText = (activeVacancy.value.ai_theses || []).join('\n')
      editVacForm.value.filtersText = (activeVacancy.value.ai_filters || []).join('\n')
    }
    notifyOk(t.value.doneReanalyzed)
  }).catch(() => {})
}

async function handleResetTemplates(tplLang) {
  if (!activeVacancy.value) return
  await runAction('reset_tpl_' + tplLang, t.value.busyResetTpl, async () => {
    const updated = await api.resetTemplates(activeVacancy.value.id, tplLang)
    activeVacancy.value = updated
    tplForm.value.invite_template = updated.invite_template || ''
    tplForm.value.reject_template = updated.reject_template || ''
    tplForm.value.letter_template = updated.letter_template || ''
    notifyOk(`${t.value.doneTplReset} (${tplLang.toUpperCase()})`)
  }).catch(() => {})
}

async function handleSaveSettings() {
  if (!activeVacancy.value) return
  await runAction('save_tpl', t.value.busySaveTpl, async () => {
    activeVacancy.value = await api.updateVacancy(activeVacancy.value.id, {
      hh_vacancy_id: tplForm.value.hh_vacancy_id,
      auto_sync_hh: tplForm.value.auto_sync_hh,
      auto_reject: tplForm.value.auto_reject,
      invite_template: tplForm.value.invite_template,
      reject_template: tplForm.value.reject_template,
      letter_template: tplForm.value.letter_template
    })
    showTemplates.value = false
    notifyOk(t.value.doneTplSaved)
  }).catch(() => {})
}

async function handleDeleteVacancy() {
  if (!activeVacancy.value) return
  if (!window.confirm(t.value.confirmDeleteVacancy)) return
  await runAction('del_vac', t.value.busyDeleteVacancy, async () => {
    await api.deleteVacancy(activeVacancy.value.id)
    activeVacancy.value = null
    showEditVacancy.value = false
    showTemplates.value = false
    await loadVacancies()
    notifyOk(t.value.doneVacancyDeleted)
  }).catch(() => {})
}

async function handleAddResumeText() {
  if (!activeVacancy.value) return
  if (!resumeInputText.value.trim()) {
    errorMsg.value = t.value.enterResumeHint
    return
  }
  await runAction('add_resume', t.value.busyEvaluateResume, async () => {
    const added = await api.addCandidate(activeVacancy.value.id, {
      full_name: resumeInputName.value,
      resume_text: resumeInputText.value,
      source: 'manual',
      lang: lang.value
    })
    resumeInputName.value = ''
    resumeInputText.value = ''
    showResumeBox.value = false
    activeVacancy.value = await api.getVacancy(activeVacancy.value.id)
    vacancies.value = await api.listVacancies()
    notifyOk(`${t.value.doneCandidateAdded}: ${added.full_name} (${added.relevance_score}%)`)
  }).catch(() => {})
}

async function handleFilesUpload(event) {
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  if (!files.length || !activeVacancy.value) return
  await runAction('upload_files', `${t.value.busyUploadFiles} (${files.length})`, async () => {
    const res = await api.uploadResumes(activeVacancy.value.id, files, lang.value)
    activeVacancy.value = await api.getVacancy(activeVacancy.value.id)
    vacancies.value = await api.listVacancies()
    notifyOk(`${t.value.doneFilesUploaded} ${res.added_count}`)
  }).catch(() => {})
}

async function handleSyncHh() {
  if (!activeVacancy.value) return
  await runAction('sync_hh', t.value.busySyncHh, async () => {
    const res = await api.syncHh(activeVacancy.value.id, lang.value)
    activeVacancy.value = await api.getVacancy(activeVacancy.value.id)
    vacancies.value = await api.listVacancies()
    if (res.added_count > 0) {
      notifyOk(`${t.value.doneSyncHhCount} ${res.added_count}`)
    } else {
      notifyOk(t.value.doneSyncHhZero)
    }
  }).catch(() => {})
}

function toggleEditContacts(cand) {
  if (editingContactsId.value === cand.id) {
    editingContactsId.value = null
    return
  }
  const c = cand.contacts || {}
  contactsDraft.value = {
    phone: c.phone || '',
    email: c.email || '',
    telegram: c.telegram || '',
    whatsapp: c.whatsapp || '',
    hh_url: c.hh_url || ''
  }
  editingContactsId.value = cand.id
}

async function handleSaveContacts(cand) {
  await runAction('save_contacts_' + cand.id, t.value.busySaveContacts, async () => {
    const merged = { ...(cand.contacts || {}), ...contactsDraft.value }
    const updated = await api.updateCandidate(cand.id, { contacts: merged })
    Object.assign(cand, updated)
    editingContactsId.value = null
    notifyOk(t.value.doneContactsSaved)
  }).catch(() => {})
}

async function setCandidateStatus(cand, status) {
  const vac = activeVacancy.value
  if (vac) {
    const currentMsg = (cand.outreach_message || '').trim()
    const inviteMsg = renderTemplateText(vac.invite_template, cand, vac)
    const rejectMsg = renderTemplateText(vac.reject_template, cand, vac)
    if (status === 'rejected' && (!currentMsg || currentMsg === inviteMsg) && rejectMsg) {
      cand.outreach_message = rejectMsg
    } else if (status === 'invited' && (!currentMsg || currentMsg === rejectMsg) && inviteMsg) {
      cand.outreach_message = inviteMsg
    }
  }

  await runAction(`status_${status}_${cand.id}`, t.value.busyUpdateStatus, async () => {
    const updated = await api.updateCandidate(cand.id, {
      status,
      outreach_message: cand.outreach_message,
      send_to_hh: true
    })
    Object.assign(cand, updated)
    const statusLabel = t.value['status_' + status] || status
    notifyOk(updated.hh_sent ? `${t.value.doneStatusSentHh} (${statusLabel})` : `${t.value.doneStatusSaved}: ${statusLabel}`)
  }).catch(() => {})
}

async function handleSaveComment(cand) {
  await runAction('save_comment_' + cand.id, t.value.busySaveComment, async () => {
    const updated = await api.updateCandidate(cand.id, {
      recruiter_comment: cand.recruiter_comment || ''
    })
    Object.assign(cand, updated)
    notifyOk(t.value.doneCommentSaved)
  }).catch(() => {})
}

async function handleGenerateLetter(cand) {
  await runAction('gen_letter_' + cand.id, t.value.busyGenLetter, async () => {
    const updated = await api.generateCoverLetter(cand.id, {
      recruiter_comment: cand.recruiter_comment || '',
      template: activeVacancy.value.letter_template || '',
      lang: lang.value
    })
    Object.assign(cand, updated)
    notifyOk(t.value.doneLetterGenerated)
  }).catch(() => {})
}

async function handleSaveLetter(cand) {
  await runAction('save_letter_' + cand.id, t.value.busySaveLetter, async () => {
    const updated = await api.updateCandidate(cand.id, {
      recruiter_comment: cand.recruiter_comment || '',
      cover_letter: cand.cover_letter || ''
    })
    Object.assign(cand, updated)
    notifyOk(t.value.doneLetterSaved)
  }).catch(() => {})
}

async function handleRemoveCandidate(candId) {
  if (!window.confirm(t.value.confirmDeleteCandidate)) return
  await runAction('del_cand_' + candId, t.value.busyDeleteCandidate, async () => {
    await api.deleteCandidate(candId)
    activeVacancy.value = await api.getVacancy(activeVacancy.value.id)
    vacancies.value = await api.listVacancies()
    notifyOk(t.value.doneCandidateDeleted)
  }).catch(() => {})
}

function hasAnyContact(cand) {
  const c = cand.contacts || {}
  return Boolean(c.phone || c.email || c.telegram || c.whatsapp || c.hh_url)
}

async function copyText(text, key) {
  try {
    await navigator.clipboard.writeText(text || '')
  } catch (_) {
    const ta = document.createElement('textarea')
    ta.value = text || ''
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    document.body.removeChild(ta)
  }
  copiedId.value = key
  setTimeout(() => {
    if (copiedId.value === key) copiedId.value = ''
  }, 1500)
}

function telegramHref(cand) {
  const tg = (cand.contacts?.telegram || '').replace(/^@/, '').trim()
  if (!tg) return ''
  return `https://t.me/${tg}?text=${encodeURIComponent(cand.outreach_message || '')}`
}

function whatsappHref(cand) {
  const digits = (cand.contacts?.whatsapp || cand.contacts?.phone || '').replace(/\D/g, '')
  if (!digits) return ''
  return `https://wa.me/${digits}?text=${encodeURIComponent(cand.outreach_message || '')}`
}

function emailHref(cand) {
  const email = (cand.contacts?.email || '').trim()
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
            :disabled="loading"
            @click="handleHhLogout"
          >✕</button>
        </span>
        <button v-else-if="health.hh_oauth_ready" class="btn" :disabled="loading" @click="handleHhLogin">
          <span v-if="busyKey === 'hh_login'" class="spinner"></span>
          {{ t.hhConnectBtn }}
        </button>

        <span class="status-pill" :class="health.ai_configured ? 'ok' : 'demo'">
          {{ health.ai_configured ? t.aiOnline : t.aiDemo }}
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
          <button class="btn btn-primary" :disabled="loading" @click="openNewVacancyForm">
            {{ t.newVacancy }}
          </button>
        </div>

        <div class="vac-list">
          <div
            v-for="v in vacancies"
            :key="v.id"
            class="vac-item"
            :class="{ active: activeVacancy?.id === v.id && !showNewForm }"
            @click="selectVacancy(v.id)"
          >
            <div class="between">
              <div class="vac-item-title">{{ v.title }}</div>
              <span v-if="busyKey === 'select_vac_' + v.id" class="spinner"></span>
            </div>
            <div class="vac-item-meta">{{ t.candidates }}: {{ v.candidates_count }}</div>
          </div>
          <p v-if="!vacancies.length && !loading" class="muted">{{ t.noVacancies }}</p>
        </div>
      </aside>

      <!-- Основная рабочая область -->
      <section class="main-col">
        <!-- Плавающий индикатор обращения к API / ИИ -->
        <div v-if="loading" class="loading-bar" role="status" aria-live="polite">
          <span class="spinner"></span>
          <span>{{ busyLabel }}</span>
        </div>

        <!-- Уведомление об ошибке -->
        <div v-if="errorMsg" class="error-bar" role="alert">
          <span>{{ errorMsg }}</span>
          <button class="bar-close" @click="errorMsg = ''">✕</button>
        </div>

        <!-- Уведомление об успешном действии -->
        <div v-if="okMsg && !loading" class="ok-bar" role="status">
          <span>✓ {{ okMsg }}</span>
          <button class="bar-close" @click="okMsg = ''">✕</button>
        </div>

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
              <span v-if="busyKey === 'import_hh'" class="spinner"></span>
              {{ t.importHhBtn }}
            </button>
            <button class="btn" type="button" :disabled="loading" @click="showRawParser = !showRawParser">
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
              <button class="btn btn-primary" :disabled="loading" @click="handleParseRawVacancy">
                <span v-if="busyKey === 'parse_raw'" class="spinner"></span>
                {{ t.parseRawBtn }}
              </button>
              <button class="btn" type="button" :disabled="loading" @click="showRawParser = false">
                {{ t.cancelBtn }}
              </button>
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
              <button
                class="btn btn-primary"
                :disabled="loading || !vacForm.title.trim()"
                @click="handleCreateVacancy"
              >
                <span v-if="busyKey === 'create_vac'" class="spinner"></span>
                {{ t.createBtn }}
              </button>
              <button v-if="activeVacancy" class="btn" :disabled="loading" @click="showNewForm = false">
                {{ t.cancelBtn }}
              </button>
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
                <button class="btn" :disabled="loading" @click="toggleEditVacancyPanel">
                  {{ t.editVacancyBtn }}
                </button>
                <button class="btn" :disabled="loading" @click="handleReanalyze">
                  <span v-if="busyKey === 'reanalyze'" class="spinner"></span>
                  {{ t.reanalyze }}
                </button>
                <button class="btn" :disabled="loading" @click="toggleTemplatesPanel">
                  {{ t.templatesBtn }}
                </button>
                <button class="btn btn-danger" :disabled="loading" @click="handleDeleteVacancy">
                  <span v-if="busyKey === 'del_vac'" class="spinner"></span>
                  {{ t.deleteVacancy }}
                </button>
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
                <input v-model="editVacForm.title" type="text" />
              </div>
              <div>
                <label>{{ t.company }}</label>
                <textarea v-model="editVacForm.company_description" rows="2"></textarea>
              </div>
              <div>
                <label>{{ t.responsibilities }}</label>
                <textarea v-model="editVacForm.responsibilities" rows="3"></textarea>
              </div>
              <div>
                <label>{{ t.requirements }}</label>
                <textarea v-model="editVacForm.requirements" rows="3"></textarea>
              </div>
              <div>
                <label>{{ t.candidateProfile }}</label>
                <textarea v-model="editVacForm.candidate_profile" rows="2"></textarea>
              </div>
              <div class="row" style="align-items: flex-start">
                <div style="flex: 1">
                  <label>{{ t.thesesEditLabel }}</label>
                  <textarea v-model="editVacForm.thesesText" rows="4"></textarea>
                </div>
                <div style="flex: 1">
                  <label>{{ t.filtersEditLabel }}</label>
                  <textarea v-model="editVacForm.filtersText" rows="4"></textarea>
                </div>
              </div>
              <div class="row">
                <button class="btn btn-primary" :disabled="loading" @click="handleSaveVacancyInputs">
                  <span v-if="busyKey === 'save_vac'" class="spinner"></span>
                  {{ t.saveVacancyBtn }}
                </button>
                <button class="btn" :disabled="loading" @click="showEditVacancy = false">
                  {{ t.cancelBtn }}
                </button>
              </div>
            </div>

            <!-- Редактируемые шаблоны и настройки hh -->
            <div v-if="showTemplates" class="sub-box form-grid">
              <div class="between">
                <div style="flex: 1; min-width: 200px">
                  <label>{{ t.hhVacancyId }}</label>
                  <input v-model="tplForm.hh_vacancy_id" type="text" placeholder="108452319" />
                </div>
                <div class="row" style="margin-top: 16px">
                  <button class="btn" :disabled="loading" @click="handleResetTemplates('ru')">
                    <span v-if="busyKey === 'reset_tpl_ru'" class="spinner"></span>
                    {{ t.loadRuTpl }}
                  </button>
                  <button class="btn" :disabled="loading" @click="handleResetTemplates('en')">
                    <span v-if="busyKey === 'reset_tpl_en'" class="spinner"></span>
                    {{ t.loadEnTpl }}
                  </button>
                </div>
              </div>
              <div class="row">
                <label class="row" style="color: var(--text); cursor: pointer">
                  <input v-model="tplForm.auto_sync_hh" type="checkbox" />
                  {{ t.autoSyncHh }}
                </label>
                <label class="row" style="color: var(--text); cursor: pointer">
                  <input v-model="tplForm.auto_reject" type="checkbox" />
                  {{ t.autoReject }}
                </label>
              </div>
              <div>
                <label>{{ t.inviteTpl }}</label>
                <textarea v-model="tplForm.invite_template" rows="2"></textarea>
              </div>
              <div>
                <label>{{ t.rejectTpl }}</label>
                <textarea v-model="tplForm.reject_template" rows="2"></textarea>
              </div>
              <div>
                <label>{{ t.letterTpl }}</label>
                <textarea v-model="tplForm.letter_template" rows="3"></textarea>
              </div>
              <div class="row">
                <button class="btn btn-primary" :disabled="loading" @click="handleSaveSettings">
                  <span v-if="busyKey === 'save_tpl'" class="spinner"></span>
                  {{ t.saveTemplates }}
                </button>
                <button class="btn" :disabled="loading" @click="showTemplates = false">
                  {{ t.cancelBtn }}
                </button>
              </div>
            </div>
          </div>

          <!-- Панель загрузки резюме и откликов -->
          <div class="card">
            <div class="between">
              <h3 style="margin: 0">{{ t.candidates }} ({{ activeVacancy.candidates?.length || 0 }})</h3>
              <div class="row">
                <button class="btn btn-primary" :disabled="loading" @click="showResumeBox = !showResumeBox">
                  {{ t.addResumeText }}
                </button>
                <label class="btn" :class="{ 'disabled-label': loading }" style="margin: 0">
                  <span v-if="busyKey === 'upload_files'" class="spinner"></span>
                  {{ t.uploadFile }}
                  <input
                    type="file"
                    multiple
                    accept=".pdf,.docx,.txt"
                    hidden
                    :disabled="loading"
                    @change="handleFilesUpload"
                  />
                </label>
                <button class="btn" :disabled="loading" @click="handleSyncHh">
                  <span v-if="busyKey === 'sync_hh'" class="spinner"></span>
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
                <button
                  class="btn btn-primary"
                  :disabled="loading || !resumeInputText.trim()"
                  @click="handleAddResumeText"
                >
                  <span v-if="busyKey === 'add_resume'" class="spinner"></span>
                  {{ t.analyzeBtn }}
                </button>
                <button class="btn" :disabled="loading" @click="showResumeBox = false">{{ t.cancelBtn }}</button>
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
                  <!-- <span class="muted">({{ cand.source }})</span> -->
                </div>
                <button
                  class="btn btn-danger"
                  style="padding: 4px 8px"
                  :disabled="loading"
                  @click="handleRemoveCandidate(cand.id)"
                >
                  <span v-if="busyKey === 'del_cand_' + cand.id" class="spinner"></span>
                  <span v-else>✕</span>
                </button>
              </div>

              <!-- Явный вывод контактов кандидата + редактирование -->
              <div class="row" style="margin-top: 8px">
                <span class="muted" style="font-weight: 600">{{ t.contactsTitle }}:</span>
                <span v-if="cand.contacts?.phone" class="chip">📞 {{ cand.contacts.phone }}</span>
                <span v-if="cand.contacts?.email" class="chip">✉ {{ cand.contacts.email }}</span>
                <span v-if="cand.contacts?.telegram" class="chip">TG: @{{ cand.contacts.telegram.replace(/^@/, '') }}</span>
                <span v-if="cand.contacts?.whatsapp" class="chip">WA: {{ cand.contacts.whatsapp }}</span>
                <a v-if="cand.contacts?.hh_url" class="chip" :href="cand.contacts.hh_url" target="_blank">hh.ru ↗</a>
                <span v-if="!hasAnyContact(cand)" class="muted">{{ t.noContacts }}</span>
                <button
                  class="btn"
                  style="padding: 3px 8px; font-size: 12px"
                  :disabled="loading"
                  @click="toggleEditContacts(cand)"
                >
                  {{ t.editContacts }}
                </button>
              </div>

              <div v-if="editingContactsId === cand.id" class="sub-box">
                <div class="row">
                  <input v-model="contactsDraft.phone" type="text" placeholder="Телефон / Phone" style="flex: 1" />
                  <input v-model="contactsDraft.email" type="text" placeholder="Email" style="flex: 1" />
                  <input v-model="contactsDraft.telegram" type="text" placeholder="Telegram (@username)" style="flex: 1" />
                  <input v-model="contactsDraft.whatsapp" type="text" placeholder="WhatsApp (7999...)" style="flex: 1" />
                  <input v-model="contactsDraft.hh_url" type="text" placeholder="Ссылка hh.ru" style="flex: 1" />
                  <button class="btn btn-primary" :disabled="loading" @click="handleSaveContacts(cand)">
                    <span v-if="busyKey === 'save_contacts_' + cand.id" class="spinner"></span>
                    {{ t.saveContacts }}
                  </button>
                  <button class="btn" :disabled="loading" @click="editingContactsId = null">
                    {{ t.cancelBtn }}
                  </button>
                </div>
              </div>

              <p style="margin: 8px 0; font-size: 14px">{{ cand.ai_summary }}</p>

              <div v-if="cand.matched_skills?.length" style="margin-top: 6px">
                <label>{{ t.matched }}</label>
                <div class="chips">
                  <span v-for="(s, i) in cand.matched_skills" :key="i" class="chip match">+ {{ s }}</span>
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
                    <span v-if="busyKey === 'status_invited_' + cand.id" class="spinner"></span>
                    {{ t.inviteAction }}
                  </button>
                  <button class="btn btn-danger" :disabled="loading" @click="setCandidateStatus(cand, 'rejected')">
                    <span v-if="busyKey === 'status_rejected_' + cand.id" class="spinner"></span>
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
                  <button class="btn" :disabled="loading" @click="handleSaveComment(cand)">
                    <span v-if="busyKey === 'save_comment_' + cand.id" class="spinner"></span>
                    {{ t.saveComment }}
                  </button>
                  <button class="btn btn-primary" :disabled="loading" @click="handleGenerateLetter(cand)">
                    <span v-if="busyKey === 'gen_letter_' + cand.id" class="spinner"></span>
                    {{ t.generateLetter }}
                  </button>
                </div>

                <div v-if="cand.cover_letter">
                  <textarea v-model="cand.cover_letter" rows="4"></textarea>
                  <div class="row" style="margin-top: 6px">
                    <button class="btn" :disabled="loading" @click="handleSaveLetter(cand)">
                      <span v-if="busyKey === 'save_letter_' + cand.id" class="spinner"></span>
                      {{ t.saveLetter }}
                    </button>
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