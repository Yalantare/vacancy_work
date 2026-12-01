<script setup>
import { ref, computed, onMounted } from 'vue'

const dict = {
  ru: {
    subtitle: 'Импорт вакансий и скрининг резюме на hh.ru',
    vacancy: 'Вакансия для проверки',
    noVacancies: 'Нет вакансий (импортируйте с вкладки ниже)',
    importVacBtn: '+ Импортировать вакансию с открытой вкладки',
    vacancyImported: 'Вакансия добавлена:',
    scanBtn: 'Оценить открытое резюме',
    scanListBtn: 'Оценить отклики со страницы',
    scanning: 'Анализируем...',
    batchDone: 'Обработано кандидатов со страницы:',
    listEmpty: 'На странице не найдено карточек списка резюме/откликов',
    fit: 'Подходит',
    maybe: 'Под вопросом',
    reject: 'Не подходит',
    matched: 'Совпало',
    missing: 'Не хватает',
    outreach: 'Шаблон ответа кандидату',
    invite: 'Пригласить',
    rejectBtn: 'Отказать',
    pasteHh: 'В поле hh.ru',
    copy: 'Копировать',
    copied: 'Скопировано!',
    lprPlaceholder: 'Комментарий для ЛПР...',
    genLetter: 'Письмо для ЛПР',
    openWebApp: 'Открыть панель HR AI ↗'
  },
  en: {
    subtitle: 'One-click hh.ru vacancy import & screening',
    vacancy: 'Target Vacancy',
    noVacancies: 'No vacancies yet (import from tab below)',
    importVacBtn: '+ Import Vacancy from Open Tab',
    vacancyImported: 'Vacancy imported:',
    scanBtn: 'Evaluate Open Resume',
    scanListBtn: 'Batch Screen Page Responses',
    scanning: 'Analyzing...',
    batchDone: 'Candidates screened from page:',
    listEmpty: 'No resume/response list cards found on this page',
    fit: 'Relevant',
    maybe: 'Partial Fit',
    reject: 'Not Relevant',
    matched: 'Matched',
    missing: 'Missing',
    outreach: 'Candidate Reply Template',
    invite: 'Invite',
    rejectBtn: 'Reject',
    pasteHh: 'Insert on hh',
    copy: 'Copy',
    copied: 'Copied!',
    lprPlaceholder: 'Notes for Hiring Manager...',
    genLetter: 'Hiring Manager Letter',
    openWebApp: 'Open HR AI Dashboard ↗'
  }
}

const lang = ref(localStorage.getItem('hrai_ext_lang') || 'ru')
const t = computed(() => dict[lang.value])
const apiUrl = ref(localStorage.getItem('hrai_api_url') || 'http://127.0.0.1:8000/api')

const vacancies = ref([])
const selectedVacancyId = ref('')
const loading = ref(false)
const error = ref('')
const importedVacTitle = ref('')
const batchSummary = ref(null)
const candidate = ref(null)
const comment = ref('')
const copiedKey = ref('')

function setLang(l) {
  lang.value = l
  localStorage.setItem('hrai_ext_lang', l)
}

async function apiFetch(path, options = {}) {
  const res = await fetch(`${apiUrl.value}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`)
  return data
}

onMounted(async () => {
  try {
    vacancies.value = await apiFetch('/vacancies')
    if (vacancies.value.length) {
      selectedVacancyId.value = vacancies.value[0].id
    }
  } catch (e) {
    error.value = `API недоступен (${apiUrl.value}): ${e.message}`
  }
})

async function extractVacancyFromActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true })
  if (!tab?.id) throw new Error('Активная вкладка не найдена')

  try {
    const response = await chrome.tabs.sendMessage(tab.id, { type: 'EXTRACT_VACANCY' })
    if (response?.ok && response.data?.title) return response.data
  } catch (_) {}

  const [{ result }] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: () => {
      const q = (s) => document.querySelector(s)?.innerText?.trim() || ''
      const qa = (s) =>
        Array.from(document.querySelectorAll(s))
          .map((el) => el.innerText.trim())
          .filter(Boolean)
          .join(', ')
      const title = q('[data-qa="vacancy-title"]') || q('h1')
      const company = q('[data-qa="vacancy-company-name"]')
      const desc = q('[data-qa="vacancy-description"]') || document.body.innerText.slice(0, 6000)
      const skills = qa('[data-qa="skills-element"], [data-qa="bloko-tag__text"]')
      const exp = q('[data-qa="vacancy-experience"]')
      const city = q('[data-qa="vacancy-view-location"], [data-qa="vacancy-view-raw-address"]')
      const idMatch = window.location.href.match(/vacancy\/(\d{6,12})/)
      return {
        title,
        company_description: company,
        responsibilities: desc,
        requirements: skills || desc.slice(0, 800),
        candidate_profile: [exp ? `Опыт: ${exp}` : '', city ? `Город: ${city}` : ''].filter(Boolean).join(' | '),
        hh_vacancy_id: idMatch ? idMatch[1] : ''
      }
    }
  })
  return result
}

async function handleImportVacancyFromTab() {
  loading.value = true
  error.value = ''
  importedVacTitle.value = ''
  try {
    const extracted = await extractVacancyFromActiveTab()
    if (!extracted?.title) {
      throw new Error('Откройте страницу вакансии (например hh.ru/vacancy/...) и повторите')
    }
    const created = await apiFetch('/vacancies', {
      method: 'POST',
      body: JSON.stringify({ ...extracted, lang: lang.value })
    })
    vacancies.value = await apiFetch('/vacancies')
    selectedVacancyId.value = created.id
    importedVacTitle.value = created.title
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function extractFromActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true })
  if (!tab?.id) throw new Error('Активная вкладка не найдена')

  try {
    const response = await chrome.tabs.sendMessage(tab.id, { type: 'EXTRACT_RESUME' })
    if (response?.ok && response.data?.resume_text) return response.data
  } catch (_) {}

  const [{ result }] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: () => {
      const q = (s) => document.querySelector(s)?.innerText?.trim() || ''
      const name = q('[data-qa="resume-personal-name"]') || q('h1')
      const text = window.getSelection()?.toString().trim() || document.body.innerText.slice(0, 10000)
      return {
        full_name: name,
        resume_text: text,
        contacts: { hh_url: window.location.href }
      }
    }
  })
  return result
}

async function extractListFromActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true })
  if (!tab?.id) throw new Error('Активная вкладка не найдена')

  try {
    const response = await chrome.tabs.sendMessage(tab.id, { type: 'EXTRACT_RESUME_LIST' })
    if (response?.ok && response.items?.length) return response.items
  } catch (_) {}

  const [{ result }] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: () => {
      const cards = Array.from(
        document.querySelectorAll(
          '[data-qa="resume-serp__resume"], [data-qa="vacancy-serp__vacancy_response"], [data-qa="negotiations-item"]'
        )
      )
      return cards.slice(0, 15).map((card, i) => {
        const a = card.querySelector('a[href*="/resume/"]') || card.querySelector('a')
        const href = a ? new URL(a.getAttribute('href') || '', window.location.origin).href : window.location.href
        return {
          full_name: a?.innerText?.trim() || `Кандидат #${i + 1}`,
          resume_text: card.innerText.trim().slice(0, 5000),
          contacts: { hh_url: href },
          source: 'extension_list'
        }
      })
    }
  })
  return result || []
}

async function handleScanAndAnalyze() {
  if (!selectedVacancyId.value) return
  loading.value = true
  error.value = ''
  batchSummary.value = null
  try {
    const extracted = await extractFromActiveTab()
    candidate.value = await apiFetch(`/vacancies/${selectedVacancyId.value}/candidates`, {
      method: 'POST',
      body: JSON.stringify({
        full_name: extracted.full_name || '',
        resume_text: extracted.resume_text || '',
        contacts: extracted.contacts || {},
        source: 'extension',
        lang: lang.value
      })
    })
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function handleScanList() {
  if (!selectedVacancyId.value) return
  loading.value = true
  error.value = ''
  candidate.value = null
  batchSummary.value = null
  try {
    const items = await extractListFromActiveTab()
    if (!items.length) {
      throw new Error(t.value.listEmpty)
    }
    const res = await apiFetch(`/vacancies/${selectedVacancyId.value}/candidates-batch`, {
      method: 'POST',
      body: JSON.stringify({ items, lang: lang.value })
    })
    batchSummary.value = res
    if (res.candidates?.length) {
      candidate.value = res.candidates.sort((a, b) => b.relevance_score - a.relevance_score)[0]
    }
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function setStatus(status) {
  if (!candidate.value) return
  loading.value = true
  try {
    candidate.value = await apiFetch(`/candidates/${candidate.value.id}`, {
      method: 'PUT',
      body: JSON.stringify({
        status,
        outreach_message: candidate.value.outreach_message,
        send_to_hh: true
      })
    })
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function pasteIntoHh() {
  if (!candidate.value) return
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true })
  if (!tab?.id) return
  try {
    await chrome.tabs.sendMessage(tab.id, {
      type: 'FILL_HH_MESSAGE',
      message: candidate.value.outreach_message
    })
  } catch (_) {
    await navigator.clipboard.writeText(candidate.value.outreach_message || '')
  }
}

async function handleGenerateLetter() {
  if (!candidate.value) return
  loading.value = true
  error.value = ''
  try {
    candidate.value = await apiFetch(`/candidates/${candidate.value.id}/cover-letter`, {
      method: 'POST',
      body: JSON.stringify({
        recruiter_comment: comment.value,
        lang: lang.value
      })
    })
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

function telegramUrl(c) {
  const tg = (c?.contacts?.telegram || '').replace(/^@/, '')
  return tg ? `https://t.me/${tg}?text=${encodeURIComponent(c.outreach_message || '')}` : ''
}

function whatsappUrl(c) {
  const digits = (c?.contacts?.whatsapp || c?.contacts?.phone || '').replace(/\D/g, '')
  return digits ? `https://wa.me/${digits}?text=${encodeURIComponent(c.outreach_message || '')}` : ''
}

function emailUrl(c) {
  const email = c?.contacts?.email
  return email ? `mailto:${email}?body=${encodeURIComponent(c.outreach_message || '')}` : ''
}

function copy(text, key) {
  navigator.clipboard.writeText(text || '')
  copiedKey.value = key
  setTimeout(() => {
    if (copiedKey.value === key) copiedKey.value = ''
  }, 1400)
}
</script>

<template>
  <div class="popup">
    <div class="head">
      <div>
        <strong>HR AI</strong>
        <div class="sub">{{ t.subtitle }}</div>
      </div>
      <div class="lang">
        <button :class="{ active: lang === 'ru' }" @click="setLang('ru')">RU</button>
        <button :class="{ active: lang === 'en' }" @click="setLang('en')">EN</button>
      </div>
    </div>

    <div v-if="error" class="err">{{ error }}</div>

    <div class="field">
      <label>{{ t.vacancy }}</label>
      <select v-model="selectedVacancyId">
        <option v-if="!vacancies.length" value="">{{ t.noVacancies }}</option>
        <option v-for="v in vacancies" :key="v.id" :value="v.id">{{ v.title }}</option>
      </select>
      <button
        class="btn"
        style="width: 100%; margin-top: 5px"
        :disabled="loading"
        @click="handleImportVacancyFromTab"
      >
        {{ t.importVacBtn }}
      </button>
    </div>

    <div v-if="importedVacTitle" class="batch-ok" style="margin-bottom: 6px">
      {{ t.vacancyImported }} <strong>{{ importedVacTitle }}</strong>
    </div>

    <div class="actions">
      <button
        class="btn primary"
        style="flex: 1"
        :disabled="loading || !selectedVacancyId"
        @click="handleScanAndAnalyze"
      >
        {{ loading ? t.scanning : t.scanBtn }}
      </button>
      <button
        class="btn"
        style="flex: 1"
        :disabled="loading || !selectedVacancyId"
        @click="handleScanList"
      >
        {{ t.scanListBtn }}
      </button>
    </div>

    <div v-if="batchSummary" class="batch-ok">
      {{ t.batchDone }} <strong>{{ batchSummary.added_count }}</strong>
    </div>

    <div v-if="candidate" class="result">
      <div class="cand-top">
        <strong>{{ candidate.full_name }}</strong>
        <span class="badge" :class="candidate.verdict">
          {{ t[candidate.verdict] }} · {{ candidate.relevance_score }}%
        </span>
      </div>

      <div class="tags" style="margin-top: 4px">
        <span v-if="candidate.contacts?.phone" class="tag">📞 {{ candidate.contacts.phone }}</span>
        <span v-if="candidate.contacts?.email" class="tag">✉️ {{ candidate.contacts.email }}</span>
        <span v-if="candidate.contacts?.telegram" class="tag">TG: @{{ candidate.contacts.telegram }}</span>
      </div>

      <p class="summary">{{ candidate.ai_summary }}</p>

      <div v-if="candidate.matched_skills?.length" class="tags">
        <span v-for="(s, i) in candidate.matched_skills" :key="i" class="tag ok">✓ {{ s }}</span>
      </div>
      <div v-if="candidate.missing_skills?.length" class="tags">
        <span v-for="(s, i) in candidate.missing_skills" :key="i" class="tag miss">— {{ s }}</span>
      </div>

      <div class="field" style="margin-top: 8px">
        <label>{{ t.outreach }}</label>
        <textarea v-model="candidate.outreach_message" rows="3"></textarea>
        <div class="actions wrap">
          <button class="btn ok-btn" @click="setStatus('invited')">{{ t.invite }}</button>
          <button class="btn danger-btn" @click="setStatus('rejected')">{{ t.rejectBtn }}</button>
          <button class="btn" @click="pasteIntoHh">{{ t.pasteHh }}</button>
          <button class="btn" @click="copy(candidate.outreach_message, 'out')">
            {{ copiedKey === 'out' ? t.copied : t.copy }}
          </button>
          <a v-if="telegramUrl(candidate)" class="btn link-btn" :href="telegramUrl(candidate)" target="_blank">TG ↗</a>
          <a v-if="whatsappUrl(candidate)" class="btn link-btn" :href="whatsappUrl(candidate)" target="_blank">WA ↗</a>
          <a v-if="emailUrl(candidate)" class="btn link-btn" :href="emailUrl(candidate)">Email ↗</a>
        </div>
      </div>

      <div class="field" style="margin-top: 8px">
        <div class="actions">
          <input v-model="comment" type="text" :placeholder="t.lprPlaceholder" style="flex: 1" />
          <button class="btn primary" :disabled="loading" @click="handleGenerateLetter">
            {{ t.genLetter }}
          </button>
        </div>
        <div v-if="candidate.cover_letter" style="margin-top: 6px">
          <textarea v-model="candidate.cover_letter" rows="4"></textarea>
          <button class="btn" style="margin-top: 4px" @click="copy(candidate.cover_letter, 'let')">
            {{ copiedKey === 'let' ? t.copied : t.copy }}
          </button>
        </div>
      </div>
    </div>

    <div class="foot">
      <a href="http://127.0.0.1:5174" target="_blank">{{ t.openWebApp }}</a>
    </div>
  </div>
</template>

<style>
body {
  margin: 0;
  font-family: Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  background: #f8fafc;
  color: #0f172a;
}
.popup {
  width: 390px;
  padding: 14px;
  box-sizing: border-box;
}
.head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}
.sub {
  font-size: 11px;
  color: #64748b;
}
.lang {
  display: flex;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  overflow: hidden;
}
.lang button {
  border: none;
  background: transparent;
  padding: 3px 7px;
  font-size: 11px;
  cursor: pointer;
  font-weight: 600;
}
.lang button.active {
  background: #2563eb;
  color: #fff;
}
.field {
  margin-bottom: 8px;
}
label {
  display: block;
  font-size: 11px;
  font-weight: 600;
  color: #64748b;
  margin-bottom: 3px;
}
select,
input,
textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 6px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 12px;
  font-family: inherit;
}
.btn {
  padding: 6px 9px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #fff;
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  color: #0f172a;
  text-decoration: none;
}
.btn.primary {
  background: #2563eb;
  border-color: #2563eb;
  color: #fff;
}
.btn.ok-btn {
  background: #16a34a;
  border-color: #16a34a;
  color: #fff;
}
.btn.danger-btn {
  border-color: #fca5a5;
  color: #dc2626;
}
.btn:disabled {
  opacity: 0.6;
}
.batch-ok {
  margin-top: 8px;
  background: #dcfce7;
  color: #15803d;
  padding: 6px 8px;
  border-radius: 6px;
  font-size: 12px;
}
.result {
  margin-top: 10px;
  padding: 10px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}
.cand-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
}
.badge {
  font-size: 11px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 999px;
}
.badge.fit {
  background: #dcfce7;
  color: #16a34a;
}
.badge.maybe {
  background: #fef3c7;
  color: #d97706;
}
.badge.reject {
  background: #fee2e2;
  color: #dc2626;
}
.summary {
  font-size: 12px;
  margin: 6px 0;
  line-height: 1.4;
}
.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 4px;
}
.tag {
  font-size: 11px;
  padding: 2px 6px;
  border-radius: 999px;
  background: #f1f5f9;
}
.tag.ok {
  background: #dcfce7;
  color: #15803d;
}
.tag.miss {
  background: #fee2e2;
  color: #b91c1c;
}
.actions {
  display: flex;
  gap: 5px;
  margin-top: 5px;
}
.actions.wrap {
  flex-wrap: wrap;
}
.err {
  background: #fee2e2;
  color: #b91c1c;
  padding: 6px 8px;
  border-radius: 6px;
  font-size: 11px;
  margin-bottom: 8px;
}
.foot {
  margin-top: 10px;
  text-align: center;
  font-size: 11px;
}
.foot a {
  color: #2563eb;
  text-decoration: none;
}
</style>
