import request from './request'

export const listCourses = () => request.get('/courses')
