import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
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
import Layout from './components/Layout'
import { ToastProvider } from './components/Toast'

export default function App() {
  return (
    <ToastProvider>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<ProfilePicker />} />
        <Route path="/profiles/new" element={<CreateProfile />} />
        <Route path="/onboarding" element={<Onboarding />} />
        <Route element={<Layout />}>
          <Route path="/board" element={<KanbanBoard />} />
          <Route path="/jobs/:id" element={<JobDetail />} />
          <Route path="/career-base" element={<CareerBase />} />
          <Route path="/strategy" element={<StrategyLibrary />} />
          <Route path="/coach" element={<CareerCoach />} />
          <Route path="/personality" element={<PersonalityTests />} />
          <Route path="/settings" element={<Settings />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
    </ToastProvider>
  )
}
