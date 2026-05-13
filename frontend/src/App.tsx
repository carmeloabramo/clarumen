import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import Landing from './pages/Landing'
import Login from './pages/Login'
import VerifyMagicLink from './pages/VerifyMagicLink'
import ProfilePicker from './pages/ProfilePicker'
import CreateProfile from './pages/CreateProfile'
import Onboarding from './pages/Onboarding'
import StrategyLibrary from './pages/StrategyLibrary'
import KanbanBoard from './pages/KanbanBoard'
import JobDetail from './pages/JobDetail'
import CareerBase from './pages/CareerBase'
import CareerCoach from './pages/CareerCoach'
import PersonalityTests from './pages/PersonalityTests'
import Settings from './pages/Settings'
import Billing from './pages/Billing'
import Home from './pages/Home'
import AdminLayout from './pages/admin/AdminLayout'
import AdminUsage from './pages/admin/AdminUsage'
import AdminPrompts from './pages/admin/AdminPrompts'
import AdminProfiles from './pages/admin/AdminProfiles'
import AdminHealth from './pages/admin/AdminHealth'
import AdminSettings from './pages/admin/AdminSettings'
import AdminFeedback from './pages/admin/AdminFeedback'
import AdminAnalytics from './pages/admin/AdminAnalytics'
import Layout from './components/Layout'
import RequireAccount from './components/RequireAccount'
import PasswordGate from './components/PasswordGate'

export default function App() {
  return (
    <PasswordGate>
    <BrowserRouter>
      <Routes>
        {/* Public */}
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<Login mode="login" />} />
        <Route path="/signup" element={<Login mode="signup" />} />
        <Route path="/verify" element={<VerifyMagicLink />} />

        {/* Requires account session */}
        <Route element={<RequireAccount />}>
          <Route path="/select-profile" element={<ProfilePicker />} />
          <Route path="/profiles/new" element={<CreateProfile />} />
          <Route path="/onboarding" element={<Onboarding />} />

          {/* Requires active profile session */}
          <Route element={<Layout />}>
            <Route path="/home" element={<Home />} />
            <Route path="/board" element={<KanbanBoard />} />
            <Route path="/jobs/:id" element={<JobDetail />} />
            <Route path="/career-base" element={<CareerBase />} />
            <Route path="/strategy" element={<StrategyLibrary />} />
            <Route path="/coach" element={<CareerCoach />} />
            <Route path="/personality" element={<PersonalityTests />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/billing" element={<Billing />} />
            <Route path="/admin" element={<AdminLayout />}>
              <Route index element={<AdminUsage />} />
              <Route path="prompts" element={<AdminPrompts />} />
              <Route path="profiles" element={<AdminProfiles />} />
              <Route path="settings" element={<AdminSettings />} />
              <Route path="health" element={<AdminHealth />} />
              <Route path="feedback" element={<AdminFeedback />} />
              <Route path="analytics" element={<AdminAnalytics />} />
            </Route>
          </Route>
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
    </PasswordGate>
  )
}
