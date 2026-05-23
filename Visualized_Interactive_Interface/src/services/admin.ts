import api from './api'
import axios from 'axios'

export const adminApi = {
  // auth
  login(payload: { username: string; password: string }) {
    return api.post('/admin-api/login', payload).then(r => r.data)
  },
  me() {
    return api.get('/admin-api/me').then(r => r.data)
  },
  // patients
  listPatients() {
    return api.get('/admin-api/patients').then(r => r.data)
  },
  getPatientInfo(label: string) {
    return api.get(`/admin-api/patients/${encodeURIComponent(label)}/info`).then(r => r.data)
  },
  getPatientProfile(label: string) {
    return api.get(`/admin-api/patients/${encodeURIComponent(label)}/profile`).then(r => r.data)
  },
  getPatientProgress(label: string) {
    return api.get(`/admin-api/patients/${encodeURIComponent(label)}/progress`).then(r => r.data)
  },
  listQuestionnaires(label: string) {
    return api.get(`/admin-api/patients/${encodeURIComponent(label)}/questionnaires`).then(r => r.data)
  },
  getQuestionnaireContent(label: string, stage: string, qBase: string) {
    return api.get(`/admin-api/patients/${encodeURIComponent(label)}/questionnaires/${stage}/${encodeURIComponent(qBase)}`).then(r => r.data)
  },
  getQuestionnaireScore(label: string, stage: string, qBase: string) {
    return api.get(`/admin-api/patients/${encodeURIComponent(label)}/questionnaires/${stage}/${encodeURIComponent(qBase)}/score`).then(r => r.data)
  },
  // dialogues
  getCounseling(label: string, stage: string) {
    return api.get(`/admin-api/patients/${encodeURIComponent(label)}/dialogues/counseling`, { params: { stage } }).then(r => r.data)
  },
  getFollowup(label: string, stage: string) {
    return api.get(`/admin-api/patients/${encodeURIComponent(label)}/dialogues/followup`, { params: { stage } }).then(r => r.data)
  },
  getEmbedded(label: string, stage: string) {
    return api.get(`/admin-api/patients/${encodeURIComponent(label)}/dialogues/embedded`, { params: { stage } }).then(r => r.data)
  },
  getReferral(label: string) {
    return api.get(`/admin-api/patients/${encodeURIComponent(label)}/dialogues/referral`).then(r => r.data)
  },
  // risk identification
  getRisk(label: string) {
    return api.get(`/admin-api/patients/${encodeURIComponent(label)}/risk`).then(r => r.data)
  },
  // review
  listReviewPatients() {
    return api.get('/admin-api/review/patients').then(r => r.data)
  },
  getReviewDetail(label: string) {
    return api.get(`/admin-api/review/patients/${encodeURIComponent(label)}`).then(r => r.data)
  },
  approveReview(label: string) {
    return api.post(`/admin-api/review/patients/${encodeURIComponent(label)}/approve`).then(r => r.data)
  },
  rejectReview(label: string) {
    return api.post(`/admin-api/review/patients/${encodeURIComponent(label)}/reject`).then(r => r.data)
  },
  // delete patient (all data)
  deletePatient(label: string) {
    return api.delete(`/admin-api/patients/${encodeURIComponent(label)}`).then(r => r.data)
  },
  // flow control (使用患者端API)
  listFlowControl() {
    return api.get('/api/admin/flow-control/list').then(r => r.data)
  },
  updateFlowControl(label: string, payload: { unlock_at: string }) {
    return api.post(`/api/admin/flow-control/update?label=${encodeURIComponent(label)}`, payload).then(r => r.data)
  }
}

