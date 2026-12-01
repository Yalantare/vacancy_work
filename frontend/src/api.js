const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api'

async function request(path, options = {}) {
  const res = await fetch(`${API_URL}${path}`, {
    headers: options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' },
    ...options
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(data.detail || `HTTP ${res.status}`)
  }
  return data
}

export const api = {
  health: () => request('/health'),
  listVacancies: () => request('/vacancies'),
  getVacancy: (id) => request(`/vacancies/${id}`),
  createVacancy: (payload) => request('/vacancies', { method: 'POST', body: JSON.stringify(payload) }),
  updateVacancy: (id, payload) => request(`/vacancies/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  resetTemplates: (id, lang) => request(`/vacancies/${id}/reset-templates?lang=${lang}`, { method: 'POST' }),
  reanalyzeVacancy: (id, lang) => request(`/vacancies/${id}/reanalyze?lang=${lang}`, { method: 'POST' }),
  deleteVacancy: (id) => request(`/vacancies/${id}`, { method: 'DELETE' }),
  importHhVacancy: (urlOrId) =>
    request('/hh/import-vacancy', { method: 'POST', body: JSON.stringify({ url_or_id: urlOrId }) }),

  addCandidate: (vacancyId, payload) =>
    request(`/vacancies/${vacancyId}/candidates`, { method: 'POST', body: JSON.stringify(payload) }),

  uploadResumes: (vacancyId, files, lang) => {
    const form = new FormData()
    for (const file of files) {
      form.append('files', file)
    }
    form.append('lang', lang)
    return request(`/vacancies/${vacancyId}/upload-resumes`, { method: 'POST', body: form })
  },

  syncHh: (vacancyId, lang) =>
    request(`/vacancies/${vacancyId}/sync-hh?lang=${lang}`, { method: 'POST' }),

  searchHh: (vacancyId, payload) =>
    request(`/vacancies/${vacancyId}/search-hh`, { method: 'POST', body: JSON.stringify(payload) }),

  updateCandidate: (id, payload) =>
    request(`/candidates/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),

  generateCoverLetter: (id, payload) =>
    request(`/candidates/${id}/cover-letter`, { method: 'POST', body: JSON.stringify(payload) }),

  deleteCandidate: (id) =>
    request(`/candidates/${id}`, { method: 'DELETE' })
}
