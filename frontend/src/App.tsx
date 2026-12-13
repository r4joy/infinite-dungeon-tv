import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { PlayPage } from './pages/PlayPage'
import { TablePage } from './pages/TablePage'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/table" element={<TablePage />} />
        <Route path="/play" element={<PlayPage />} />
        <Route path="*" element={<Navigate to="/table" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
