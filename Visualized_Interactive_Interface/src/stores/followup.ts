import { defineStore } from 'pinia'

export const useFollowupStore = defineStore('followup', {
  state: () => ({
    pushText: '' as string,
    nextStage: '' as string,
    urls: [] as string[],
  }),
  actions: {
    setPush(text: string, stage: string, urls?: string[]) {
      this.pushText = text || ''
      this.nextStage = stage || ''
      this.urls = urls || []
    },
    reset() {
      this.pushText = ''
      this.nextStage = ''
      this.urls = []
    },
  },
})

