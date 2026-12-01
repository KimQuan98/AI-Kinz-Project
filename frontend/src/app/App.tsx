import { lazy, Suspense } from 'react'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { LoadingRows } from '../components/states'
import { AppShell } from '../layouts/AppShell'
import { AppProvider } from './context'
import HomePage from '../pages/Home/HomePage'

const ProjectsPage = lazy(() => import('../pages/Projects/ProjectsPage'))
const ImageStudioPage = lazy(() => import('../pages/ImageStudio/ImageStudioPage'))
const VideoStudioPage = lazy(() => import('../pages/VideoStudio/VideoStudioPage'))
const GeneratorPage = lazy(() => import('../pages/Generator/GeneratorPage'))
const QueuePage = lazy(() => import('../pages/Queue/QueuePage'))
const ModelCenterPage = lazy(() => import('../pages/ModelCenter/ModelCenterPage'))
const SettingsPage = lazy(() => import('../pages/Settings/SettingsPage'))
const NotFoundPage = lazy(() => import('../pages/NotFoundPage'))

export default function App() {
  return (
    <AppProvider>
      <BrowserRouter basename="/studio">
        <Suspense fallback={<div className="content"><LoadingRows rows={4} /></div>}>
          <Routes>
            <Route element={<AppShell />}>
              <Route index element={<HomePage />} />
              <Route path="projects" element={<ProjectsPage />} />
              <Route path="image" element={<ImageStudioPage />} />
              <Route path="video" element={<VideoStudioPage />} />
              <Route path="generate" element={<GeneratorPage />} />
              <Route path="queue" element={<QueuePage />} />
              <Route path="models" element={<ModelCenterPage />} />
              <Route path="settings" element={<SettingsPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Route>
          </Routes>
        </Suspense>
      </BrowserRouter>
    </AppProvider>
  )
}
