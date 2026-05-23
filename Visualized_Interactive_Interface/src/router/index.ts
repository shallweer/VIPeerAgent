import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/store/auth'
import { usePatientStore } from '@/stores/patient'

const EnrollPage = () => import('@/pages/Enroll.vue')
const LoginPage = () => import('@/pages/Login.vue')
// 患者端页面
const PatientLayout = () => import('@/layouts/PatientLayout.vue')
const T0List = () => import('@/pages/T0List.vue')
const Questionnaire = () => import('@/pages/Questionnaire.vue')
const ChatPsychological = () => import('@/pages/ChatPsychological.vue')
const ChatQA = () => import('@/pages/ChatQA.vue')
const ChatFollowup = () => import('@/pages/ChatFollowup.vue')
const ChatReferral = () => import('@/pages/ChatReferral.vue')
const FollowupPush = () => import('@/pages/FollowupPush.vue')
const StageList = () => import('@/pages/StageList.vue')
const EndPage = () => import('@/pages/End.vue')
const EndReferralPage = () => import('@/pages/EndReferral.vue') // 新增：转诊结束页
const ReviewWait = () => import('@/pages/ReviewWait.vue')
// 管理端页面
const AdminLogin = () => import('@/views/AdminLogin.vue')
const AdminLayout = () => import('@/layouts/AdminLayout.vue')
const AdminDashboard = () => import('@/views/AdminDashboard.vue')
const PatientsList = () => import('@/views/PatientsList.vue')
const PatientDetail = () => import('@/views/PatientDetail.vue')
const ReviewList = () => import('@/views/ReviewList.vue')
const FlowControl = () => import('@/views/FlowControl.vue')
const ReviewDetail = () => import('@/views/ReviewDetail.vue')

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/signup' },
    // 患者端入口（不需要布局）
    { path: '/signup', component: EnrollPage },
    { path: '/login', component: LoginPage },
    // 患者端主要页面（使用布局）
    {
      path: '/',
      component: PatientLayout,
      children: [
        { path: 't0', component: T0List },
        { path: 'questionnaire/:name', component: Questionnaire, props: true },
        { path: 'chat/psychological', component: ChatPsychological },
        { path: 'chat/qa', component: ChatQA },
        { path: 'chat/followup', component: ChatFollowup },
        { path: 'chat/referral', component: ChatReferral },
        { path: 'followup-push', component: FollowupPush },
        { path: 'stage/:stage', component: StageList, props: true },
        { path: 'end', component: EndPage },
        { path: 'end-referral', component: EndReferralPage },
        { path: 'review-wait', component: ReviewWait },

      ]
    },
    // 管理端
    { path: '/admin/login', component: AdminLogin },
    {
      path: '/admin',
      component: AdminLayout,
      meta: { requiresAuth: true },
      children: [
        { path: '', redirect: '/admin/dashboard' },
        { path: 'dashboard', component: AdminDashboard },
        { path: 'patients', component: PatientsList },
        { path: 'patients/:label', component: PatientDetail, props: true },
        { path: 'review', component: ReviewList },
        { path: 'review/:label', component: ReviewDetail, props: true },
        { path: 'flow-control', component: FlowControl },
      ]
    },
    { path: '/:pathMatch(.*)*', redirect: '/signup' }
  ]
})

router.beforeEach((to) => {
  const auth = useAuthStore()
  if (to.meta.requiresAuth && !auth.isAuthed) {
    return { path: '/admin/login', query: { redirect: to.fullPath } }
  }

  // 患者端：若该患者整体流程已结束（status === 'finished'），
  // 则禁止进入对话/问卷/随访等页面，统一重定向到结束页。
  const patient = usePatientStore()
  if (patient.isLogged && patient.status === 'finished') {
    const allowPaths = ['/login', '/signup']
    const allowChildPaths = ['/end', '/end-referral']
    if (
      !allowPaths.includes(to.path) &&
      !(to.path.startsWith('/end') || allowChildPaths.some(p => to.path.endsWith(p)))
    ) {
      return {
        path: '/end',
        query: {
          message: encodeURIComponent(patient.finish_reason || ''),
        }
      }
    }
  }
})

export default router
