<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'

const dict = {
  ru: {
    subtitle: 'Импорт вакансий и скрининг резюме на hh.ru',
    vacancy: 'Вакансия для проверки',
    noVacancies: 'Нет вакансий (импортируйте с вкладки ниже)',
    importVacBtn: '+ Импортировать вакансию с открытой вкладки',
    scanBtn: 'Оценить открытое резюме',
    scanListBtn: 'Оценить отклики со страницы',
    listEmpty: 'На странице не найдено карточек списка резюме/откликов',
    fit: 'Подходит',
    maybe: 'Под вопросом',
    reject: 'Не подходит',
    status_new: 'Новый',
    status_invited: 'Приглашен',
    status_rejected: 'Отказ',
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
    saveLetter: 'Сохранить',
    openWebApp: 'Открыть панель HR AI ↗',
    busyInit: 'Загружаем список вакансий...',
    busyImportVac: 'ИИ анализирует вакансию с вкладки...',
    busyScanOne: 'ИИ проверяет резюме по фильтрам...',
    busyScanList: 'ИИ пакетно оценивает список со страницы...',
    busyStatus: 'Сохраняем статус кандидата...',
    busyLetter: 'ИИ формирует письмо для ЛПР...',
    busySaveLetter: 'Сохраняем письмо...',
    doneVacImported: 'Вакансия добавлена:',
    doneScanOne: 'Резюме оценено:',
    doneBatch: 'Обработано кандидатов со страницы:',
    doneStatus: 'Статус обновлён:',
    donePasted: 'Текст вставлен в поле ответа на странице',
    doneCopiedFallback: 'Поле ответа не найдено — текст скопирован в буфер',
    doneLetter: 'Письмо для ЛПР сформировано',
    doneLetterSaved: 'Письмо сохранено'
  },
  en: {
    subtitle: 'One-click hh.ru vacancy import & screening',
    vacancy: 'Target Vacancy',
    noVacancies: 'No vacancies yet (import from tab below)',
    importVacBtn: '+ Import Vacancy from Open Tab',
    scanBtn: 'Evaluate Open Resume',
    scanListBtn: 'Batch Screen Page Responses',
    listEmpty: 'No resume/response list cards found on this page',
    fit: 'Relevant',
    maybe: 'Partial Fit',
    reject: 'Not Relevant',
    status_new: 'New',
    status_invited: 'Invited',
    status_rejected: 'Rejected',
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
    saveLetter: 'Save',
    openWebApp: 'Open HR AI Dashboard ↗',
    busyInit: 'Loading vacancies...',
    busyImportVac: 'AI is analyzing vacancy from tab...',
    busyScanOne: 'AI is screening open resume...',
    busyScanList: 'AI is batch-screening page list...',
    busyStatus: 'Updating candidate status...',
    busyLetter: 'AI is generating Hiring Manager letter...',
    busySaveLetter: 'Saving letter...',
    doneVacImported: 'Vacancy imported:',
    doneScanOne: 'Resume screened:',
    doneBatch: 'Candidates screened from page:',
    doneStatus: 'Status updated:',
    donePasted: 'Inserted into reply box on page',
    doneCopiedFallback: 'No reply box on page — copied to clipboard',
    doneLetter: 'Hiring Manager letter generated',
    doneLetterSaved: 'Letter saved'
  }
}

const lang = ref(localStorage.getItem('hrai_ext_lang') || 'ru')
const t = computed(() => dict[lang.value])
const apiUrl = ref(localStorage.getItem('hrai_api_url') || 'http://127.0.0.1:8000/api')

const vacancies = ref([])
const selectedVacancyId = ref('')
const busyKey = ref('')
const busyLabel = ref('')
const loading = computed(() => Boolean(busyKey.value))
const error = ref('')
const okMsg = ref('')
const candidate = ref(null)
const comment = ref('')
const copiedKey = ref('')
let okTimer = null

function setLang(l) {
  lang.value = l
  localStorage.setItem('hrai_ext_lang', l)
}

function notifyOk(msg) {
  okMsg.value = msg
  if (okTimer) clearTimeout(okTimer)
  okTimer = setTimeout(() => {
    if (okMsg.value === msg) okMsg.value = ''
  }, 4000)
}

async function runAction(key, label, fn) {
  if (busyKey.value) return
  busyKey.value = key
  busyLabel.value = label
  error.value = ''
  try {
    return await fn()
  } catch (e) {
    okMsg.value = ''
    error.value = e.message || String(e)
    throw e
  } finally {
    busyKey.value = ''
    busyLabel.value = ''
  }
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
  await runAction('init', t.value.busyInit, async () => {
    vacancies.value = await apiFetch('/vacancies')
    if (vacancies.value.length) {
      selectedVacancyId.value = vacancies.value[0].id
    }
  }).catch((e) => {
    error.value = `API недоступен (${apiUrl.value}): ${e.message}`
  })
})

onUnmounted(() => {
  if (okTimer) clearTimeout(okTimer)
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
  await runAction('import_vac', t.value.busyImportVac, async () => {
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
    notifyOk(`${t.value.doneVacImported} ${created.title}`)
  }).catch(() => {})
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
  await runAction('scan_one', t.value.busyScanOne, async () => {
    const extracted = await extractFromActiveTab()
    const created = await apiFetch(`/vacancies/${selectedVacancyId.value}/candidates`, {
      method: 'POST',
      body: JSON.stringify({
        full_name: extracted.full_name || '',
        resume_text: extracted.resume_text || '',
        contacts: extracted.contacts || {},
        source: 'extension',
        lang: lang.value
      })
    })
    candidate.value = created
    comment.value = created.recruiter_comment || ''
    notifyOk(`${t.value.doneScanOne} ${created.full_name} (${created.relevance_score}%)`)
  }).catch(() => {})
}

async function handleScanList() {
  if (!selectedVacancyId.value) return
  await runAction('scan_list', t.value.busyScanList, async () => {
    const items = await extractListFromActiveTab()
    if (!items.length) {
      throw new Error(t.value.listEmpty)
    }
    const res = await apiFetch(`/vacancies/${selectedVacancyId.value}/candidates-batch`, {
      method: 'POST',
      body: JSON.stringify({ items, lang: lang.value })
    })
    if (res.candidates?.length) {
      candidate.value = res.candidates.sort((a, b) => b.relevance_score - a.relevance_score)[0]
      comment.value = candidate.value.recruiter_comment || ''
    }
    notifyOk(`${t.value.doneBatch} ${res.added_count}`)
  }).catch(() => {})
}

async function setStatus(status) {
  if (!candidate.value) return
  const vac = vacancies.value.find((v) => v.id === selectedVacancyId.value)
  if (vac) {
    const currentMsg = (candidate.value.outreach_message || '').trim()
    const inviteMsg = renderTemplateText(vac.invite_template, candidate.value, vac)
    const rejectMsg = renderTemplateText(vac.reject_template, candidate.value, vac)
    if (status === 'rejected' && (!currentMsg || currentMsg === inviteMsg) && rejectMsg) {
      candidate.value.outreach_message = rejectMsg
    } else if (status === 'invited' && (!currentMsg || currentMsg === rejectMsg) && inviteMsg) {
      candidate.value.outreach_message = inviteMsg
    }
  }

  await runAction('status_' + status, t.value.busyStatus, async () => {
    candidate.value = await apiFetch(`/candidates/${candidate.value.id}`, {
      method: 'PUT',
      body: JSON.stringify({
        status,
        outreach_message: candidate.value.outreach_message,
        send_to_hh: true
      })
    })
    notifyOk(`${t.value.doneStatus} ${t.value['status_' + status] || status}`)
  }).catch(() => {})
}

async function pasteIntoHh() {
  if (!candidate.value) return
  const msgText = candidate.value.outreach_message || ''
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true })
  if (!tab?.id) return

  let inserted = false
  try {
    const res = await chrome.tabs.sendMessage(tab.id, {
      type: 'FILL_HH_MESSAGE',
      message: msgText
    })
    inserted = Boolean(res?.ok)
  } catch (_) {}

  if (!inserted) {
    try {
      const [{ result }] = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        args: [msgText],
        func: (text) => {
          const input =
            document.querySelector('textarea[data-qa="negotiations-new-message-text"]') ||
            document.querySelector('textarea[name="message"]') ||
            document.querySelector('textarea')
          if (!input) return false
          input.focus()
          input.value = text
          input.dispatchEvent(new Event('input', { bubbles: true }))
          input.dispatchEvent(new Event('change', { bubbles: true }))
          return true
        }
      })
      inserted = Boolean(result)
    } catch (_) {}
  }

  if (inserted) {
    notifyOk(t.value.donePasted)
  } else {
    await navigator.clipboard.writeText(msgText)
    notifyOk(t.value.doneCopiedFallback)
  }
}

async function handleGenerateLetter() {
  if (!candidate.value) return
  await runAction('gen_letter', t.value.busyLetter, async () => {
    candidate.value = await apiFetch(`/candidates/${candidate.value.id}/cover-letter`, {
      method: 'POST',
      body: JSON.stringify({
        recruiter_comment: comment.value,
        lang: lang.value
      })
    })
    notifyOk(t.value.doneLetter)
  }).catch(() => {})
}

async function handleSaveLetter() {
  if (!candidate.value) return
  await runAction('save_letter', t.value.busySaveLetter, async () => {
    candidate.value = await apiFetch(`/candidates/${candidate.value.id}`, {
      method: 'PUT',
      body: JSON.stringify({
        recruiter_comment: comment.value,
        cover_letter: candidate.value.cover_letter
      })
    })
    notifyOk(t.value.doneLetterSaved)
  }).catch(() => {})
}

function telegramUrl(c) {
  const tg = (c?.contacts?.telegram || '').replace(/^@/, '').trim()
  return tg ? `https://t.me/${tg}?text=${encodeURIComponent(c.outreach_message || '')}` : ''
}

function whatsappUrl(c) {
  const digits = (c?.contacts?.whatsapp || c?.contacts?.phone || '').replace(/\D/g, '')
  return digits ? `https://wa.me/${digits}?text=${encodeURIComponent(c.outreach_message || '')}` : ''
}

function emailUrl(c) {
  const email = (c?.contacts?.email || '').trim()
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

    <div v-if="loading" class="loading-box">
      <span class="spin"></span>
      <span>{{ busyLabel }}</span>
    </div>

    <div v-if="error" class="err">{{ error }}</div>

    <div v-if="okMsg && !loading" class="batch-ok" style="margin-bottom: 8px">
      {{ okMsg }}
    </div>

    <div class="field">
      <label>{{ t.vacancy }}</label>
      <select v-model="selectedVacancyId" :disabled="loading">
        <option v-if="!vacancies.length" value="">{{ t.noVacancies }}</option>
        <option v-for="v in vacancies" :key="v.id" :value="v.id">{{ v.title }}</option>
      </select>
      <button
        class="btn"
        style="width: 100%; margin-top: 5px"
        :disabled="loading"
        @click="handleImportVacancyFromTab"
      >
        <span v-if="busyKey === 'import_vac'" class="spin"></span>
        {{ t.importVacBtn }}
      </button>
    </div>

    <div class="actions">
      <button
        class="btn primary"
        style="flex: 1"
        :disabled="loading || !selectedVacancyId"
        @click="handleScanAndAnalyze"
      >
        <span v-if="busyKey === 'scan_one'" class="spin"></span>
        {{ t.scanBtn }}
      </button>
      <button
        class="btn"
        style="flex: 1"
        :disabled="loading || !selectedVacancyId"
        @click="handleScanList"
      >
        <span v-if="busyKey === 'scan_list'" class="spin"></span>
        {{ t.scanListBtn }}
      </button>
    </div>

    <div v-if="candidate" class="result">
      <div class="cand-top">
        <strong>{{ candidate.full_name }}</strong>
        <div style="display: flex; gap: 4px; align-items: center">
          <span class="tag">{{ t['status_' + candidate.status] || candidate.status }}</span>
          <span class="badge" :class="candidate.verdict">
            {{ t[candidate.verdict] }} · {{ candidate.relevance_score }}%
          </span>
        </div>
      </div>

      <div class="tags" style="margin-top: 4px">
        <span v-if="candidate.contacts?.phone" class="tag">📞 {{ candidate.contacts.phone }}</span>
        <span v-if="candidate.contacts?.email" class="tag">✉ {{ candidate.contacts.email }}</span>
        <span v-if="candidate.contacts?.telegram" class="tag">TG: @{{ candidate.contacts.telegram.replace(/^@/, '') }}</span>
      </div>

      <p class="summary">{{ candidate.ai_summary }}</p>

      <div v-if="candidate.matched_skills?.length" class="tags">
        <span v-for="(s, i) in candidate.matched_skills" :key="i" class="tag ok">+ {{ s }}</span>
      </div>
      <div v-if="candidate.missing_skills?.length" class="tags">
        <span v-for="(s, i) in candidate.missing_skills" :key="i" class="tag miss">— {{ s }}</span>
      </div>

      <div class="field" style="margin-top: 8px">
        <label>{{ t.outreach }}</label>
        <textarea v-model="candidate.outreach_message" rows="3"></textarea>
        <div class="actions wrap">
          <button class="btn ok-btn" :disabled="loading" @click="setStatus('invited')">
            <span v-if="busyKey === 'status_invited'" class="spin"></span>
            {{ t.invite }}
          </button>
          <button class="btn danger-btn" :disabled="loading" @click="setStatus('rejected')">
            <span v-if="busyKey === 'status_rejected'" class="spin"></span>
            {{ t.rejectBtn }}
          </button>
          <button class="btn" :disabled="loading" @click="pasteIntoHh">{{ t.pasteHh }}</button>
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
            <span v-if="busyKey === 'gen_letter'" class="spin"></span>
            {{ t.genLetter }}
          </button>
        </div>
        <div v-if="candidate.cover_letter" style="margin-top: 6px">
          <textarea v-model="candidate.cover_letter" rows="4"></textarea>
          <div class="actions" style="margin-top: 4px">
            <button class="btn" :disabled="loading" @click="handleSaveLetter">
              <span v-if="busyKey === 'save_letter'" class="spin"></span>
              {{ t.saveLetter }}
            </button>
            <button class="btn" @click="copy(candidate.cover_letter, 'let')">
              {{ copiedKey === 'let' ? t.copied : t.copy }}
            </button>
          </div>
        </div>
      </div>
    </div>

    <div class="foot">
      <a href="http://127.0.0.1:5173" target="_blank">{{ t.openWebApp }}</a>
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
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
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
  cursor: not-allowed;
}
.loading-box {
  display: flex;
  align-items: center;
  gap: 7px;
  background: #eff6ff;
  color: #1d4ed8;
  border: 1px solid #bfdbfe;
  padding: 6px 9px;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 600;
  margin-bottom: 8px;
}
.spin {
  display: inline-block;
  width: 12px;
  height: 12px;
  border: 2px solid currentColor;
  border-right-color: transparent;
  border-radius: 50%;
  animation: ext-spin 0.65s linear infinite;
  flex-shrink: 0;
}
@keyframes ext-spin {
  to {
    transform: rotate(360deg);
  }
}
.batch-ok {
  background: #dcfce7;
  color: #15803d;
  padding: 6px 8px;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 600;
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