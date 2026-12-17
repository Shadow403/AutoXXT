import { defineStore } from 'pinia'
import { getAvatarBlob, getProfile, restoreLogin } from '@/api/auth'

const HISTORY_KEY = 'xxt_login_history'
const MAX_HISTORY = 8

function loadHistory() {
  try {
    const raw = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]')
    if (!Array.isArray(raw)) return []
    return raw
      .filter((item) => item && item.token && item.uid)
      .slice(0, MAX_HISTORY)
  } catch (e) {
    return []
  }
}

const initialToken = localStorage.getItem('xxt_token') || ''
const initialHistory = loadHistory()
const initialProfileEntry = initialHistory.find((item) => item.token === initialToken)
const initialProfile = initialProfileEntry
  ? {
      uid: initialProfileEntry.uid,
      nickname: initialProfileEntry.nickname,
      school: initialProfileEntry.school,
      avatar: initialProfileEntry.avatar || '',
      token: initialProfileEntry.token
    }
  : null

export const useUserStore = defineStore('user', {
  state: () => ({
    token: initialToken,
    profile: initialProfile,
    avatarUrl: '',
    history: initialHistory
  }),
  getters: {
    isLoggedIn: (state) => !!state.token,
    nickname: (state) => state.profile?.nickname || '未登录',
    avatar: (state) => state.avatarUrl || '',
    otherAccounts: (state) =>
      state.history.filter((h) => h.token !== state.token && h.uid !== state.profile?.uid)
  },
  actions: {
    setToken(token) {
      this.token = token
      localStorage.setItem('xxt_token', token)
    },
    logout() {
      this.revokeAvatar()
      this.token = ''
      this.profile = null
      localStorage.removeItem('xxt_token')
    },
    revokeAvatar() {
      if (this.avatarUrl) {
        try {
          URL.revokeObjectURL(this.avatarUrl)
        } catch (e) {
          /* ignore */
        }
      }
      this.avatarUrl = ''
    },
    async loadAvatar() {
      this.revokeAvatar()
      if (!this.profile?.avatar) return
      try {
        const blob = await getAvatarBlob()
        if (!(blob instanceof Blob) || (blob.type && !blob.type.startsWith('image/'))) return
        this.avatarUrl = URL.createObjectURL(blob)
      } catch (e) {
        this.avatarUrl = ''
      }
    },
    async fetchProfile() {
      if (!this.token) return
      this.revokeAvatar()
      this.profile = await getProfile()
      await this.loadAvatar()
      return this.profile
    },
    rememberAccount(account) {
      if (!account?.token || !account?.uid) return
      const entry = {
        uid: String(account.uid),
        nickname: String(account.nickname || '学习通用户'),
        school: String(account.school || ''),
        avatar: String(account.avatar || ''),
        token: String(account.token),
        last_login_at: new Date().toISOString()
      }
      const rest = this.history.filter(
        (h) => h.uid !== entry.uid && h.token !== entry.token
      )
      this.history = [entry, ...rest].slice(0, MAX_HISTORY)
      localStorage.setItem(HISTORY_KEY, JSON.stringify(this.history))
    },
    rememberCurrentAccount() {
      if (!this.token || !this.profile?.uid) return
      this.rememberAccount({ ...this.profile, token: this.token })
    },
    removeHistoryAccount(token) {
      this.history = this.history.filter((h) => h.token !== token)
      localStorage.setItem(HISTORY_KEY, JSON.stringify(this.history))
    },
    async switchAccount(token) {
      const res = await restoreLogin(token)
      this.setToken(res.token || token)
      this.profile = null
      try {
        await this.fetchProfile()
      } catch (e) {
        this.profile = {
          uid: res.uid || '',
          nickname: res.nickname || '学习通用户',
          school: res.school || '',
          avatar: res.avatar || '',
          token: res.token || token
        }
      }
      this.rememberCurrentAccount()
      return this.profile
    }
  }
})
