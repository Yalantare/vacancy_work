// Контент-скрипт для чтения одиночного резюме, списков поиска/откликов и подстановки ответа на hh.ru

function textOf(selector, root = document) {
  const el = root.querySelector(selector)
  return el ? el.innerText.trim() : ''
}

function allTextsOf(selector, root = document) {
  return Array.from(root.querySelectorAll(selector))
    .map((el) => el.innerText.trim())
    .filter(Boolean)
}

function parseCurrentPageVacancy() {
  const title = textOf('[data-qa="vacancy-title"]') || textOf('h1')
  const company = textOf('[data-qa="vacancy-company-name"]')
  const description = textOf('[data-qa="vacancy-description"]') || document.body.innerText.slice(0, 6000)
  const skills = allTextsOf('[data-qa="skills-element"], [data-qa="bloko-tag__text"]').join(', ')
  const exp = textOf('[data-qa="vacancy-experience"]')
  const schedule = textOf('[data-qa="common-employment-text"], [data-qa="vacancy-view-employment-mode"]')
  const city = textOf('[data-qa="vacancy-view-location"], [data-qa="vacancy-view-raw-address"]')
  const idMatch = window.location.href.match(/vacancy\/(\d{6,12})/)

  const profileParts = [
    exp ? `Опыт: ${exp}` : '',
    schedule ? `Формат: ${schedule}` : '',
    city ? `Город: ${city}` : ''
  ].filter(Boolean)

  return {
    title,
    company_description: company,
    responsibilities: description,
    requirements: skills || description.slice(0, 800),
    candidate_profile: profileParts.join(' | '),
    hh_vacancy_id: idMatch ? idMatch[1] : ''
  }
}

function parseCurrentPageResume() {
  const selection = window.getSelection()?.toString().trim()
  const fullName =
    textOf('[data-qa="resume-personal-name"]') ||
    textOf('h1[data-qa="bloko-header-1"]') ||
    ''

  const position = textOf('[data-qa="resume-block-title-position"]')
  const salary = textOf('[data-qa="resume-block-salary"]')
  const skills = allTextsOf('[data-qa="bloko-tag__text"]').join(', ')
  const experience = textOf('[data-qa="resume-block-experience"]')
  const about = textOf('[data-qa="resume-block-skills-content"]')

  const phone = textOf('[data-qa="resume-contacts-phone"]')
  const email = textOf('[data-qa="resume-contact-email"]')
  const contactsBlock = textOf('[data-qa="resume-block-contacts"]') || ''
  const tgMatch = contactsBlock.match(/(?:t\.me\/|@)([A-Za-z0-9_]{4,32})/)

  const structured = [
    fullName ? `ФИО: ${fullName}` : '',
    position ? `Должность: ${position}` : '',
    salary ? `Ожидания: ${salary}` : '',
    skills ? `Навыки: ${skills}` : '',
    experience ? `Опыт работы:\n${experience}` : '',
    about ? `О себе:\n${about}` : ''
  ]
    .filter(Boolean)
    .join('\n\n')

  const fallbackBody = selection || document.body.innerText.slice(0, 10000)

  return {
    full_name: fullName,
    resume_text: structured.length > 80 ? structured : fallbackBody,
    contacts: {
      phone,
      email,
      telegram: tgMatch ? tgMatch[1] : '',
      hh_url: window.location.href
    }
  }
}

function parseResumeListOnPage() {
  const selectors = [
    '[data-qa="resume-serp__resume"]',
    '[data-qa="vacancy-serp__vacancy_response"]',
    '[data-qa="negotiations-item"]'
  ]
  let cards = []
  for (const sel of selectors) {
    const found = Array.from(document.querySelectorAll(sel))
    if (found.length) {
      cards = found
      break
    }
  }

  return cards.slice(0, 15).map((card, idx) => {
    const titleLink =
      card.querySelector('a[data-qa="serp-item__title"]') ||
      card.querySelector('a[href*="/resume/"]') ||
      card.querySelector('a')
    const href = titleLink ? new URL(titleLink.getAttribute('href') || '', window.location.origin).href : window.location.href
    const name =
      textOf('[data-qa="resume-serp__resume-fullname"]', card) ||
      textOf('[data-qa="negotiations-item-title"]', card) ||
      (titleLink ? titleLink.innerText.trim() : `Кандидат #${idx + 1}`)

    return {
      full_name: name,
      resume_text: card.innerText.trim().slice(0, 5000),
      contacts: { hh_url: href },
      source: 'extension_list'
    }
  })
}

function fillMessageOnPage(message) {
  const input =
    document.querySelector('textarea[data-qa="negotiations-new-message-text"]') ||
    document.querySelector('textarea[name="message"]') ||
    document.querySelector('textarea')

  if (!input) return false
  input.focus()
  input.value = message
  input.dispatchEvent(new Event('input', { bubbles: true }))
  input.dispatchEvent(new Event('change', { bubbles: true }))
  return true
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type === 'EXTRACT_VACANCY') {
    sendResponse({ ok: true, data: parseCurrentPageVacancy() })
  } else if (msg?.type === 'EXTRACT_RESUME') {
    sendResponse({ ok: true, data: parseCurrentPageResume() })
  } else if (msg?.type === 'EXTRACT_RESUME_LIST') {
    sendResponse({ ok: true, items: parseResumeListOnPage() })
  } else if (msg?.type === 'FILL_HH_MESSAGE') {
    sendResponse({ ok: fillMessageOnPage(msg.message || '') })
  }
  return true
})
