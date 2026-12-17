import { defineStore } from 'pinia'
import { listTasks } from '@/api/assignment'

export const useTaskStore = defineStore('task', {
  state: () => ({
    tasks: [],
    loading: false
  }),
  actions: {
    async fetchTasks() {
      this.loading = true
      try {
        this.tasks = await listTasks()
      } finally {
        this.loading = false
      }
    }
  }
})
