import { defineStore } from 'pinia'

const stageOrder = ['T0', 'T1', 'T2', 'T3', 'T4'] as const

export const usePatientStore = defineStore('patient', {
  state: () => ({
    name: localStorage.getItem('patient_name') || '' as string,
    id: (localStorage.getItem('patient_id') || '') as string,
    current_stage: (localStorage.getItem('patient_current_stage') as (typeof stageOrder)[number]) || 'T0',
    risk_group: (localStorage.getItem('patient_risk_group') || '') as string | undefined,
    status: (localStorage.getItem('patient_status') || 'ongoing') as 'ongoing' | 'finished',
    finish_reason: (localStorage.getItem('patient_finish_reason') || '') as string,
  }),
  getters: {
    displayStage(state) {
      return state.current_stage
    },
    isLogged(state) {
      return !!(state.name && state.id)
    }
  },
  actions: {
    login(name: string, id: string, status: 'ongoing' | 'finished' = 'ongoing', finish_reason: string = '') {
      this.name = name
      this.id = id.toUpperCase()
      this.status = status
      this.finish_reason = finish_reason
      localStorage.setItem('patient_name', this.name)
      localStorage.setItem('patient_id', this.id)
      localStorage.setItem('patient_status', this.status)
      localStorage.setItem('patient_finish_reason', this.finish_reason)
    },
    setProgress(data: any) {
      if (data?.current_stage) {
        this.current_stage = data.current_stage
        localStorage.setItem('patient_current_stage', this.current_stage)
      }
      if (data?.risk_group) {
        this.risk_group = data.risk_group
        localStorage.setItem('patient_risk_group', this.risk_group || '')
      }
      if (data?.status) {
        this.status = data.status
        localStorage.setItem('patient_status', this.status)
      }
      if (data?.finish_reason !== undefined) {
        this.finish_reason = data.finish_reason || ''
        localStorage.setItem('patient_finish_reason', this.finish_reason)
      }
    },
    setRiskGroup(r: string) {
      this.risk_group = r
      localStorage.setItem('patient_risk_group', this.risk_group || '')
    },
    reset() {
      this.$reset()
      localStorage.removeItem('patient_name')
      localStorage.removeItem('patient_id')
      localStorage.removeItem('patient_current_stage')
      localStorage.removeItem('patient_risk_group')
      localStorage.removeItem('patient_status')
      localStorage.removeItem('patient_finish_reason')
    },
  },
})

