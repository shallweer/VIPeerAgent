import axios from 'axios'

const API_BASE = (() => {
  // 优先使用环境变量配置
  if (typeof import.meta !== 'undefined' && import.meta.env && import.meta.env.VITE_API_BASE) {
    return import.meta.env.VITE_API_BASE
  }
  
  // 开发环境兜底配置
  let host = (typeof window !== 'undefined' && window.location && window.location.hostname) ? window.location.hostname : 'localhost'
  if (host === '0.0.0.0' || host === '') host = 'localhost'
  const proto = (typeof window !== 'undefined' && window.location && window.location.protocol.startsWith('https')) ? 'https' : 'http'
  return `${proto}://${host}:8000`
})()

const instance = axios.create({
  baseURL: API_BASE,
  timeout: 60000,
})

export const api = {
  // 报名
  enrollPreview(data: {
    name: string
    basic_answers: Record<string, string>
    bsi_answers: Record<string, string>
  }) {
    return instance.post('/api/enroll/preview-bsi', data).then(r => r.data)
  },
  enrollCommit(data: {
    name: string
    patient_id?: string
    basic_answers: Record<string, string>
    bsi_answers: Record<string, string>
  }) {
    return instance.post('/api/enroll/commit', data).then(r => r.data)
  },
  // 登录
  login(data: { name: string; patient_id: string }) {
    return instance.post('/api/auth/login', data).then(r => r.data)
  },
  // 通过手机号找回编号
  retrieveId(phone: string) {
    return instance.post('/api/auth/retrieve-id', { phone }).then(r => r.data)
  },
  // 问卷
  listT0Missing(name: string, patient_id: string) {
    return instance
      .get('/api/questionnaires/t0-missing', { params: { name, patient_id } })
      .then(r => r.data)
  },
  listMissing(name: string, patient_id: string, stage: string) {
    return instance
      .get('/api/questionnaires/missing', { params: { name, patient_id, stage } })
      .then(r => r.data)
  },
  design(name: string, opts?: { pname?: string; patient_id?: string; stage?: string }) {
    const params: any = { name }
    if (opts?.pname && opts?.patient_id) {
      params.pname = opts.pname
      params.patient_id = opts.patient_id
      if (opts.stage) params.stage = opts.stage
    }
    return instance.get('/api/questionnaires/design', { params }).then(r => r.data)
  },
  submitQuestionnaire(data: {
    name: string
    patient_id: string
    stage: string
    questionnaire: string
    answers: Record<string, string>
  }) {
    return instance.post('/api/questionnaires/submit', data).then(r => r.data)
  },
  // 阶段完成
  completeT0(name: string, patient_id: string) {
    return instance
      .post('/api/stage/t0/complete', null, { params: { name, patient_id } })
      .then(r => r.data)
  },
  completeStage(name: string, patient_id: string, stage: string) {
    return instance
      .post('/api/stage/complete', null, { params: { name, patient_id, stage } })
      .then(r => r.data)
  },
  // 对话 - 心理咨询
  pcdHistory(name: string, patient_id: string) {
    return instance
      .get('/api/dialogue/psychological/history', { params: { name, patient_id, _t: Date.now() } })
      .then(r => r.data)
  },
  pcdHistoryByStage(name: string, patient_id: string, stage: string) {
    return instance
      .get('/api/dialogue/psychological/history-by-stage', { params: { name, patient_id, stage, _t: Date.now() } })
      .then(r => r.data)
  },
  pcdSend(data: { name: string; patient_id: string; text: string; stage?: string }) {
    return instance.post('/api/dialogue/psychological/send', data).then(r => r.data)
  },
  pcdEnd(data: { name: string; patient_id: string }) {
    return instance.post('/api/dialogue/psychological/end', data).then(r => r.data)
  },
  pcdConfirmTodo(data: { name: string; patient_id: string }) {
    return instance.post('/api/dialogue/psychological/confirm-todo', data).then(r => r.data)
  },
  // 文章推送页（用于断点恢复）
  articlePushEnter(name: string, patient_id: string) {
    return instance.post('/api/article-push/enter', { name, patient_id }).then(r => r.data)
  },
  articlePushPayload(name: string, patient_id: string) {
    return instance.get('/api/article-push/payload', { params: { name, patient_id } }).then(r => r.data)
  },
  articlePushLeave(name: string, patient_id: string, action: string = 'ack') {
    return instance.post('/api/article-push/leave', { name, patient_id, action }).then(r => r.data)
  },

  // 对话 - 加强随访
  efuHistory(name: string, patient_id: string) {
    return instance
      .get('/api/dialogue/followup/history', { params: { name, patient_id } })
      .then(r => r.data)
  },
  efuSend(data: { name: string; patient_id: string; text: string }) {
    return instance.post('/api/dialogue/followup/send', data).then(r => r.data)
  },
  efuEnd(data: { name: string; patient_id: string }) {
    return instance.post('/api/dialogue/followup/end', data).then(r => r.data)
  },
  // 对话 - 嵌入式问答
  // 嵌入式问答（单窗口顺序对话）
  qaHistory(name: string, patient_id: string) {
    return instance
      .get('/api/dialogue/qa2/history', { params: { name, patient_id } })
      .then(r => r.data)
  },
  qaSend(data: { name: string; patient_id: string; text: string }) {
    return instance.post('/api/dialogue/qa2/send', data).then(r => r.data)
  },
  qaEnd(data: { name: string; patient_id: string }) {
    return instance.post('/api/dialogue/qa/end', data).then(r => r.data)
  },
  // 对话 - 专业转诊
  prHistory(name: string, patient_id: string) {
    return instance
      .get('/api/dialogue/referral/history', { params: { name, patient_id } })
      .then(r => r.data)
  },
  prSend(data: { name: string; patient_id: string; text: string }) {
    return instance.post('/api/dialogue/referral/send', data).then(r => r.data)
  },
  prEnd(data: { name: string; patient_id: string }) {
    return instance.post('/api/dialogue/referral/end', data).then(r => r.data)
  },
  // 进度
  progress(name: string, patient_id: string) {
    return instance.get('/api/progress', { params: { name, patient_id } }).then(r => r.data)
  },
  reviewStatus(name: string, patient_id: string) {
    return instance
      .get('/api/review/status', { params: { name, patient_id } })
      .then(r => r.data)
  },
  // 断点续做：获取最近流程
  lastFlow(name: string, patient_id: string) {
    return instance
      .get('/api/last-flow', { params: { name, patient_id } })
      .then(r => r.data)
  },
  // 设置阶段
  setStage(data: { name: string; patient_id: string; stage: string }) {
    return instance.post('/api/progress/set-stage', data).then(r => r.data)
  },
}

export default instance

