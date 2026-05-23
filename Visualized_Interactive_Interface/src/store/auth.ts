import { defineStore } from 'pinia'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: localStorage.getItem('admin_token') || '',
    username: localStorage.getItem('admin_username') || ''
  }),
  getters: {
    isAuthed: (s) => !!s.token
  },
  actions: {
    setToken(token: string, username: string) {
      this.token = token
      this.username = username
      localStorage.setItem('admin_token', token)
      localStorage.setItem('admin_username', username)
    },
    logout() {
      this.token = ''
      this.username = ''
      localStorage.removeItem('admin_token')
      localStorage.removeItem('admin_username')
    }
  }
})

